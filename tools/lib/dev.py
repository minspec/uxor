"""Contributor daily-driver CLI logic backing ``./tools/dev``.

Pure stdlib port wrapping UXor's verified repository commands (``docs/CI.md``,
``CONTRIBUTING.md``) with injectable adapters for unit testing and ``--dry-run``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Any
from urllib.parse import urlsplit

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

from tools.lib.commit_msg import MANAGED_HOOK_MARKER, render_commit_msg_hook
from tools.lib.config import PHPSTAN_CONFIG_REL, load_project_config
from tools.lib.doctor import TRACKS, CommandResult
from tools.lib.kit import REPO_ROOT, list_recipes

_DEFAULT_SITE_BASE_PATH = urlsplit(load_project_config(REPO_ROOT)["docsUrl"]).path.rstrip("/") or "/uxor"

_MAGO_VERSION_RE = re.compile(r'^\s*version\s*=\s*"([^"]+)"', re.MULTILINE)

SUBCOMMANDS: tuple[str, ...] = (
    "bootstrap",
    "up",
    "down",
    "check",
    "php",
    "phpstan",
    "mago",
    "mate",
    "lint-kit",
    "site",
    "e2e",
    "hooks",
)


@dataclass(frozen=True)
class CommandSpec:
    argv: tuple[str, ...]
    cwd: Path | None = None
    env_overrides: Mapping[str, str] = field(default_factory=dict)
    display: str | None = None


@dataclass(frozen=True)
class PhpLintAction:
    patterns: tuple[str, ...]
    display: str


Action = CommandSpec | PhpLintAction


def _default_which(name: str) -> str | None:
    return shutil.which(name)


def _default_is_file(path: Path) -> bool:
    return path.is_file()


def _default_is_dir(path: Path) -> bool:
    return path.is_dir()


def _default_read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def _default_list_tracked_files(repo_root: Path, patterns: Sequence[str]) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z", "--", *patterns],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files failed (exit {proc.returncode}): {err}")
    raw = proc.stdout.decode("utf-8", errors="surrogateescape")
    return sorted({item for item in raw.split("\0") if item})


def _default_capture_cmd(
    argv: Sequence[str],
    cwd: Path | None = None,
    timeout: float = 5.0,
    env: Mapping[str, str] | None = None,
) -> CommandResult:
    try:
        proc = subprocess.run(
            list(argv),
            cwd=str(cwd) if cwd is not None else None,
            env=dict(env) if env is not None else None,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
    except FileNotFoundError:
        return CommandResult(returncode=127, stderr=f"not found: {argv[0]}")
    except subprocess.TimeoutExpired:
        return CommandResult(returncode=124, stderr=f"timed out after {timeout:.0f}s")
    except OSError as exc:
        return CommandResult(returncode=126, stderr=str(exc))


def _default_is_docker_php_running(repo_root: Path) -> bool:
    if not shutil.which("docker"):
        return False
    res = _default_capture_cmd(
        ["docker", "compose", "ps", "--status", "running", "--services"],
        cwd=repo_root / "test-host",
        timeout=5.0,
    )
    if res.returncode != 0:
        return False
    services = {line.strip() for line in res.stdout.splitlines() if line.strip()}
    return "php" in services


def _default_run_command(spec: CommandSpec, base_env: Mapping[str, str]) -> int:
    env = dict(base_env)
    env.update(spec.env_overrides)
    try:
        proc = subprocess.run(
            list(spec.argv),
            cwd=str(spec.cwd) if spec.cwd is not None else None,
            env=env,
            check=False,
        )
        return proc.returncode
    except FileNotFoundError:
        sys.stderr.write(f"tools/dev: command not found: {spec.argv[0]}\n")
        return 127
    except OSError as exc:
        sys.stderr.write(f"tools/dev: failed to execute {spec.argv[0]}: {exc}\n")
        return 126


@dataclass
class DevContext:
    repo_root: Path = REPO_ROOT
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    which: Callable[[str], str | None] = _default_which
    is_file: Callable[[Path], bool] = _default_is_file
    is_dir: Callable[[Path], bool] = _default_is_dir
    read_text: Callable[[Path], str | None] = _default_read_text
    list_recipes: Callable[[Path], list[str]] = list_recipes
    list_tracked_files: Callable[[Path, Sequence[str]], list[str]] = _default_list_tracked_files
    is_docker_php_running: Callable[[Path], bool] = _default_is_docker_php_running
    run_command: Callable[[CommandSpec, Mapping[str, str]], int] = _default_run_command
    capture_cmd: Callable[[Sequence[str], Path | None, float], CommandResult] = _default_capture_cmd


def format_command(action: Action, repo_root: Path) -> str:
    """Format a ``CommandSpec`` or ``PhpLintAction`` as a clean shell-quoted line."""
    if isinstance(action, PhpLintAction):
        return action.display
    if action.display is not None:
        return action.display

    parts: list[str] = []
    for key, value in action.env_overrides.items():
        parts.append(f"{key}={shlex.quote(value)}")
    parts.extend(shlex.quote(token) for token in action.argv)
    cmd = " ".join(parts)

    if action.cwd is not None and action.cwd != repo_root:
        try:
            rel = action.cwd.relative_to(repo_root).as_posix()
        except ValueError:
            rel = str(action.cwd)
        return f"(cd {shlex.quote(rel)} && {cmd})"
    return cmd


def _read_mago_version(ctx: DevContext, config_path: Path) -> str | None:
    content = ctx.read_text(config_path)
    if not content:
        return None
    if tomllib is not None:
        try:
            data = tomllib.loads(content)
            ver = data.get("version")
            if isinstance(ver, str) and ver.strip():
                return ver.strip()
        except ValueError:
            pass
    match = _MAGO_VERSION_RE.search(content)
    return match.group(1) if match else None


def _recipe_src_dirs(ctx: DevContext) -> list[str]:
    dirs: list[str] = []
    for recipe in ctx.list_recipes(ctx.repo_root):
        if ctx.is_dir(ctx.repo_root / recipe / "src"):
            dirs.append(f"{recipe}/src")
    return dirs


def _recipe_template_dirs_from_test_host(ctx: DevContext) -> list[str]:
    dirs: list[str] = ["templates"]
    for recipe in ctx.list_recipes(ctx.repo_root):
        if ctx.is_dir(ctx.repo_root / recipe / "templates"):
            dirs.append(f"../{recipe}/templates")
    return dirs


def _phpstan_actions(ctx: DevContext, extra_args: Sequence[str] = ()) -> list[Action]:
    root = ctx.repo_root
    src_dirs = _recipe_src_dirs(ctx)
    targets = (*src_dirs, "test-host/src/DataTable", "test-host/tests")
    return [
        CommandSpec(
            argv=("php", "bin/console", "cache:warmup", "--env=test"),
            cwd=root / "test-host",
        ),
        CommandSpec(
            argv=(
                "tools/ci/phpstan/vendor/bin/phpstan",
                "analyse",
                "--no-progress",
                f"--configuration={PHPSTAN_CONFIG_REL}",
                "--autoload-file=test-host/vendor/autoload.php",
                *extra_args,
                "--",
                *targets,
            ),
            cwd=root,
        ),
    ]


def _plan_bootstrap(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool]:
    track = "all"
    dry_run = False
    idx = 0
    arg_list = list(args)
    while idx < len(arg_list):
        arg = arg_list[idx]
        if arg in ("--dry-run", "--print"):
            dry_run = True
        elif arg == "--for":
            if idx + 1 >= len(arg_list):
                raise ValueError("Missing value for --for <track>.")
            track = arg_list[idx + 1]
            idx += 1
        elif arg.startswith("--for="):
            track = arg.split("=", 1)[1]
        else:
            raise ValueError(f"Unknown option for bootstrap: {arg}")
        idx += 1

    if track not in TRACKS:
        raise ValueError(f"Invalid --for track {track!r} (expected one of: {', '.join(TRACKS)}).")

    root = ctx.repo_root
    actions: list[Action] = []
    if track in ("docs", "all"):
        actions.append(
            CommandSpec(
                argv=("composer", "install", "--working-dir=website", "--no-interaction", "--no-progress"),
                cwd=root,
            )
        )
    if track in ("recipe", "php", "all"):
        actions.append(
            CommandSpec(
                argv=("composer", "install", "--working-dir=test-host", "--no-interaction", "--no-progress"),
                cwd=root,
            )
        )
        actions.append(
            CommandSpec(
                argv=("php", "bin/console", "tailwind:build"),
                cwd=root / "test-host",
            )
        )
    if track in ("php", "all"):
        actions.append(
            CommandSpec(
                argv=(
                    "composer",
                    "install",
                    "--working-dir=tools/ci/phpstan",
                    "--no-interaction",
                    "--no-progress",
                    "--no-plugins",
                    "--no-scripts",
                ),
                cwd=root,
            )
        )
        actions.append(
            CommandSpec(
                argv=("php", "bin/console", "cache:warmup", "--env=test"),
                cwd=root / "test-host",
            )
        )
    if track in ("e2e", "all"):
        actions.append(CommandSpec(argv=("npm", "ci"), cwd=root))
    return actions, dry_run


def _strip_local_dry_run(args: Sequence[str]) -> tuple[list[str], bool]:
    kept: list[str] = []
    dry_run = False
    for arg in args:
        if arg in ("--dry-run", "--print"):
            dry_run = True
        else:
            kept.append(arg)
    return kept, dry_run


def _plan_up(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool]:
    extra, dry_run = _strip_local_dry_run(args)
    th = ctx.repo_root / "test-host"
    actions: list[Action] = [
        CommandSpec(argv=("docker", "compose", "up", "--wait", *extra), cwd=th),
        CommandSpec(argv=("docker", "compose", "exec", "-T", "php", "bin/console", "tailwind:build"), cwd=th),
    ]
    return actions, dry_run


def _plan_down(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool]:
    extra, dry_run = _strip_local_dry_run(args)
    th = ctx.repo_root / "test-host"
    return [CommandSpec(argv=("docker", "compose", "down", *extra), cwd=th)], dry_run


def _plan_php(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool]:
    extra, dry_run = _strip_local_dry_run(args)
    if extra:
        raise ValueError(f"Unknown argument(s) for php: {' '.join(extra)}")
    root = ctx.repo_root
    th = root / "test-host"
    twig_dirs = _recipe_template_dirs_from_test_host(ctx)
    lint_patterns: tuple[str, ...] = ("*.php", ":(exclude)website/**", "test-host/bin/console", "test-host/bin/phpunit")
    lint_extra = "test-host/bin/console test-host/bin/phpunit"
    actions: list[Action] = [
        CommandSpec(argv=("composer", "validate", "--no-check-publish", "--strict"), cwd=th),
        CommandSpec(argv=("php", "bin/console", "tailwind:build"), cwd=th),
        PhpLintAction(
            patterns=lint_patterns,
            display=(
                "{ git ls-files -z '*.php' ':(exclude)website/**'; "
                f"git ls-files -z {lint_extra}; }} "
                "| xargs -0 -n1 php -l -f"
            ),
        ),
        CommandSpec(argv=("php", "bin/console", "lint:twig", *twig_dirs), cwd=th),
        CommandSpec(argv=("php", "bin/phpunit"), cwd=th, env_overrides={"CREATE_SNAPSHOTS": "false"}),
        *_phpstan_actions(ctx),
    ]
    return actions, dry_run


def _plan_mago(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool, Path]:
    dry_run = False
    target_website = False
    custom_args: list[str] = []
    arg_list = list(args)

    if "--" in arg_list:
        sep_idx = arg_list.index("--")
        pre = arg_list[:sep_idx]
        custom_args = arg_list[sep_idx + 1 :]
    else:
        pre = arg_list

    rest_pre: list[str] = []
    for token in pre:
        if token in ("--dry-run", "--print"):
            dry_run = True
        elif not rest_pre and not target_website and token == "website":
            target_website = True
        else:
            rest_pre.append(token)

    if rest_pre:
        custom_args = rest_pre + custom_args

    target_cwd = ctx.repo_root / "website" if target_website else ctx.repo_root
    if not custom_args:
        actions: list[Action] = [
            CommandSpec(argv=("mago", "lint"), cwd=target_cwd),
            CommandSpec(argv=("mago", "analyze"), cwd=target_cwd),
        ]
    elif custom_args[0].startswith("-"):
        actions = [
            CommandSpec(argv=("mago", "lint", *custom_args), cwd=target_cwd),
            CommandSpec(argv=("mago", "analyze", *custom_args), cwd=target_cwd),
        ]
    else:
        actions = [CommandSpec(argv=("mago", *custom_args), cwd=target_cwd)]

    return actions, dry_run, target_cwd


def _plan_mate(ctx: DevContext, args: Sequence[str]) -> tuple[CommandSpec, bool]:
    th = ctx.repo_root / "test-host"
    if ctx.is_docker_php_running(ctx.repo_root):
        # Always pass -T (disable pseudo-TTY) while keeping stdin open so MCP stdio (`mate serve`) never gets corrupted.
        return (
            CommandSpec(
                argv=("docker", "compose", "exec", "-T", "php", "vendor/bin/mate", *args),
                cwd=th,
            ),
            True,
        )
    return (
        CommandSpec(
            argv=("php", "vendor/bin/mate", *args),
            cwd=th,
        ),
        False,
    )


def _plan_site(ctx: DevContext, args: Sequence[str]) -> tuple[list[Action], bool, str | None]:
    dry_run = False
    out_dir: str | None = None
    idx = 0
    arg_list = list(args)
    while idx < len(arg_list):
        arg = arg_list[idx]
        if arg in ("--dry-run", "--print"):
            dry_run = True
        elif arg == "--out":
            if idx + 1 >= len(arg_list):
                raise ValueError("Missing value for --out <dir>.")
            out_dir = arg_list[idx + 1]
            idx += 1
        elif arg.startswith("--out="):
            out_dir = arg.split("=", 1)[1]
        else:
            raise ValueError(f"Unknown option for site: {arg}")
        idx += 1

    root = ctx.repo_root
    target_dir = out_dir if out_dir is not None else "<temp-dir>"
    actions: list[Action] = [
        PhpLintAction(
            patterns=("website/*.php", "website/bin/build"),
            display="git ls-files -z 'website/*.php' website/bin/build | xargs -0 -r -n1 php -l -f",
        ),
        CommandSpec(argv=("vendor/bin/phpunit",), cwd=root / "website"),
        CommandSpec(
            argv=("bash", "tools/build-static.sh", target_dir, "--website-only", f"--base-path={_DEFAULT_SITE_BASE_PATH}"),
            cwd=root,
        ),
    ]
    return actions, dry_run, out_dir


def _run_php_lint(ctx: DevContext, action: PhpLintAction, stderr: Any) -> int:
    try:
        files = ctx.list_tracked_files(ctx.repo_root, action.patterns)
    except RuntimeError as exc:
        stderr.write(f"tools/dev: {exc}\n")
        return 1
    for rel in files:
        rc = ctx.run_command(CommandSpec(argv=("php", "-l", "-f", rel), cwd=ctx.repo_root), ctx.env)
        if rc != 0:
            return rc
    return 0


def _execute_actions(ctx: DevContext, actions: Sequence[Action], *, dry_run: bool, stdout: Any, stderr: Any) -> int:
    if dry_run:
        for action in actions:
            stdout.write(format_command(action, ctx.repo_root) + "\n")
        return 0

    for action in actions:
        if isinstance(action, PhpLintAction):
            rc = _run_php_lint(ctx, action, stderr)
        else:
            rc = ctx.run_command(action, ctx.env)
        if rc != 0:
            return rc
    return 0


def _capture_cmd(
    ctx: DevContext,
    argv: Sequence[str],
    cwd: Path | None = None,
    timeout: float = 5.0,
) -> CommandResult:
    if ctx.capture_cmd is _default_capture_cmd:
        return _default_capture_cmd(argv, cwd, timeout, env=ctx.env)
    return ctx.capture_cmd(argv, cwd, timeout)


def _find_managed_hook_header(content: str) -> str | None:
    for line in content.splitlines():
        if line.startswith(MANAGED_HOOK_MARKER):
            return line.strip()
    return None


def _resolve_hooks_target(ctx: DevContext) -> tuple[bool, str | None, Path | None, str | None]:
    """Inspect ``core.hooksPath`` and resolve ``hooks/commit-msg``.

    Returns ``(has_custom_hooks_path, custom_hooks_path_value, hook_path, error_message)``.
    """
    cfg = _capture_cmd(ctx, ["git", "config", "--get", "core.hooksPath"], ctx.repo_root, 5.0)
    if cfg.returncode == 0:
        return True, cfg.stdout.strip(), None, None

    rev = _capture_cmd(ctx, ["git", "rev-parse", "--git-path", "hooks/commit-msg"], ctx.repo_root, 5.0)
    raw = rev.stdout.strip()
    if rev.returncode != 0 or not raw:
        detail = rev.stderr.strip() or f"exit {rev.returncode}"
        return False, None, None, f"unable to resolve git hooks path ({detail})"

    raw_path = Path(raw)
    hook_path = raw_path if raw_path.is_absolute() else (ctx.repo_root / raw_path)
    return False, None, Path(os.path.normpath(hook_path)), None


def _handle_hooks(ctx: DevContext, args: Sequence[str], *, global_dry_run: bool, stdout: Any, stderr: Any) -> int:
    dry_run = global_dry_run
    force = False
    positional: list[str] = []
    for arg in args:
        if arg in ("--dry-run", "--print"):
            dry_run = True
        elif arg == "--force":
            force = True
        elif arg.startswith("-"):
            raise ValueError(f"Unknown option for hooks: {arg}")
        else:
            positional.append(arg)

    if len(positional) > 1:
        raise ValueError(f"Unexpected arguments for hooks: {' '.join(positional)}")
    action = positional[0] if positional else "status"
    if action not in ("install", "uninstall", "status"):
        raise ValueError(f"Unknown hooks action {action!r} (expected: install, uninstall, status).")
    if force and action != "install":
        raise ValueError("--force is only supported with 'hooks install'.")

    root = ctx.repo_root

    if action == "status" and dry_run:
        stdout.write(
            format_command(CommandSpec(argv=("git", "config", "--get", "core.hooksPath"), cwd=root), root) + "\n"
        )
        stdout.write(
            format_command(
                CommandSpec(argv=("git", "rev-parse", "--git-path", "hooks/commit-msg"), cwd=root),
                root,
            )
            + "\n"
        )
        return 0

    has_custom_path, custom_path_val, hook_path, resolve_err = _resolve_hooks_target(ctx)

    if action == "install":
        if has_custom_path:
            shown = custom_path_val or "(empty)"
            stderr.write(
                f"tools/dev: refusing to install commit-msg hook because git config core.hooksPath is set ({shown}).\n"
                "UXor will not modify or unset core.hooksPath to protect unrelated hooks.\n"
            )
            return 1
        if resolve_err or hook_path is None:
            stderr.write(f"tools/dev: {resolve_err or 'unable to locate hooks/commit-msg'}.\n")
            return 1

        if hook_path.is_dir() and not hook_path.is_symlink():
            stderr.write(f"tools/dev: refusing to overwrite directory at {hook_path}.\n")
            return 1
        if hook_path.is_symlink():
            if not force:
                stderr.write(
                    f"tools/dev: refusing to overwrite existing non-UXor hook symlink at {hook_path}.\n"
                    "Inspect it first, or re-run with --force to replace it.\n"
                )
                return 1
        elif hook_path.exists():
            try:
                existing = hook_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                stderr.write(f"tools/dev: cannot read existing hook at {hook_path}: {exc}\n")
                return 1
            if _find_managed_hook_header(existing) is None and not force:
                stderr.write(
                    f"tools/dev: refusing to overwrite existing non-UXor hook at {hook_path}.\n"
                    "Inspect it first, or re-run with --force to replace it.\n"
                )
                return 1

        try:
            script = render_commit_msg_hook(root)
        except ValueError as exc:
            stderr.write(f"tools/dev: {exc}\n")
            return 1

        if dry_run:
            stdout.write(f"write self-contained commit-msg hook -> {hook_path} (mode 0755)\n")
            return 0

        try:
            hook_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".commit-msg-", dir=str(hook_path.parent))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(script)
                os.chmod(tmp_path, 0o755)
                os.replace(tmp_path, hook_path)
            except OSError:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        except OSError as exc:
            stderr.write(f"tools/dev: failed to install commit-msg hook at {hook_path}: {exc}\n")
            return 1

        stdout.write(f"Installed self-contained UXor commit-msg hook at {hook_path}.\n")
        return 0

    if action == "uninstall":
        if has_custom_path:
            shown = custom_path_val or "(empty)"
            stderr.write(
                f"tools/dev: refusing to uninstall hooks because git config core.hooksPath is set ({shown}).\n"
                "UXor will not modify or unset core.hooksPath or remove hooks from a custom hooks path.\n"
            )
            return 1
        if resolve_err or hook_path is None:
            stderr.write(f"tools/dev: {resolve_err or 'unable to locate hooks/commit-msg'}.\n")
            return 1

        if not hook_path.exists() and not hook_path.is_symlink():
            stdout.write(f"Git commit-msg hook is not installed ({hook_path} is not present).\n")
            return 0
        if hook_path.is_symlink() or not hook_path.is_file():
            stderr.write(f"tools/dev: refusing to remove non-UXor hook at {hook_path}.\n")
            return 1

        try:
            existing = hook_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            stderr.write(f"tools/dev: cannot read {hook_path}: {exc}\n")
            return 1
        if _find_managed_hook_header(existing) is None:
            stderr.write(
                f"tools/dev: refusing to remove non-UXor hook at {hook_path} "
                f"(missing '{MANAGED_HOOK_MARKER}' header).\n"
            )
            return 1

        if dry_run:
            stdout.write(f"remove UXor commit-msg hook: {hook_path}\n")
            return 0

        try:
            hook_path.unlink()
        except OSError as exc:
            stderr.write(f"tools/dev: failed to remove {hook_path}: {exc}\n")
            return 1

        stdout.write(f"Uninstalled UXor commit-msg hook ({hook_path}).\n")
        return 0

    # status
    if has_custom_path:
        shown = custom_path_val or "(empty)"
        stdout.write(
            f"Git hooks: custom core.hooksPath is active ({shown}); UXor managed commit-msg hook is not installed.\n"
        )
        return 0
    if resolve_err or hook_path is None:
        stderr.write(f"tools/dev: {resolve_err or 'unable to locate hooks/commit-msg'}.\n")
        return 1

    if not hook_path.exists() and not hook_path.is_symlink():
        stdout.write(f"Git hooks: not installed ({hook_path}; run ./tools/dev hooks install to enable)\n")
        return 0
    if hook_path.is_symlink() or not hook_path.is_file():
        stdout.write(f"Git hooks: unrelated hook active at {hook_path} (not managed by UXor)\n")
        return 0

    try:
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        stderr.write(f"tools/dev: cannot read {hook_path}: {exc}\n")
        return 1

    header = _find_managed_hook_header(existing)
    if header is not None:
        header_label = header.lstrip("#").strip()
        if os.access(hook_path, os.X_OK):
            stdout.write(f"Git hooks: installed ({header_label} at {hook_path})\n")
        else:
            stdout.write(
                f"Git hooks: installed but not executable ({header_label} at {hook_path}; "
                "run ./tools/dev hooks install to repair)\n"
            )
        return 0

    stdout.write(f"Git hooks: unrelated hook active at {hook_path} (not managed by UXor)\n")
    return 0


def _usage() -> str:
    return (
        "Usage: tools/dev [--dry-run|--print] <subcommand> [args...]\n"
        "\n"
        "Daily contributor driver wrapping UXor's verified repository commands.\n"
        "\n"
        "Global options:\n"
        "  --dry-run, --print   Print resolved commands without executing them\n"
        "  -h, --help           Show this help message\n"
        "\n"
        "Subcommands:\n"
        "  bootstrap [--for=docs|recipe|php|e2e|all]  Install dependencies for a contributor track\n"
        "  up [compose-args...]                       Start test-host Docker stack and build Tailwind\n"
        "  down [compose-args...]                     Stop test-host Docker stack\n"
        "  check [check-args...]                      Run ./tools/check\n"
        "  php                                        Run test-host PHP syntax, Twig lint, PHPUnit, and PHPStan\n"
        "  phpstan [phpstan-args...]                  Run PHPStan level 8 via tools/ci/phpstan\n"
        "  mago [website] [-- <mago-args...>]         Run Mago lint & analyze at repo root or website/\n"
        "  mate [mate-args...]                        Run Symfony AI Mate (Docker container if running, else native)\n"
        "  lint-kit                                   Check kit archive allowlist, ux-toolkit-kit-lint, and kit-debug\n"
        "  site [--out <dir>]                         Run website PHP syntax, PHPUnit, and static site build check\n"
        "  e2e [playwright-args...]                   Run Playwright E2E tests\n"
        "  hooks [install [--force]|uninstall|status] Manage self-contained commit-msg hook in .git/hooks\n"
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    ctx: DevContext | None = None,
    stdout: Any = None,
    stderr: Any = None,
) -> int:
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    dev_ctx = ctx if ctx is not None else DevContext()
    raw = list(sys.argv[1:] if argv is None else argv)

    global_dry_run = False
    idx = 0
    while idx < len(raw):
        tok = raw[idx]
        if tok in ("--dry-run", "--print"):
            global_dry_run = True
            idx += 1
        elif tok in ("-h", "--help"):
            out.write(_usage())
            return 0
        else:
            break

    if idx >= len(raw):
        err.write(f"tools/dev: Missing subcommand.\n\n{_usage()}")
        return 64

    subcommand = raw[idx]
    sub_args = raw[idx + 1 :]

    if subcommand == "help":
        out.write(_usage())
        return 0

    if subcommand not in SUBCOMMANDS:
        err.write(f"tools/dev: Unknown subcommand {subcommand!r}.\n\n{_usage()}")
        return 64

    try:
        if subcommand == "bootstrap":
            actions, local_dry = _plan_bootstrap(dev_ctx, sub_args)
            return _execute_actions(dev_ctx, actions, dry_run=(global_dry_run or local_dry), stdout=out, stderr=err)

        if subcommand == "up":
            actions, local_dry = _plan_up(dev_ctx, sub_args)
            return _execute_actions(dev_ctx, actions, dry_run=(global_dry_run or local_dry), stdout=out, stderr=err)

        if subcommand == "down":
            actions, local_dry = _plan_down(dev_ctx, sub_args)
            return _execute_actions(dev_ctx, actions, dry_run=(global_dry_run or local_dry), stdout=out, stderr=err)

        if subcommand == "check":
            kept, local_dry = _strip_local_dry_run(sub_args)
            spec = CommandSpec(argv=("./tools/check", *kept), cwd=dev_ctx.repo_root)
            return _execute_actions(dev_ctx, [spec], dry_run=(global_dry_run or local_dry), stdout=out, stderr=err)

        if subcommand == "php":
            actions, local_dry = _plan_php(dev_ctx, sub_args)
            dry = global_dry_run or local_dry
            if not dry:
                if not dev_ctx.is_file(dev_ctx.repo_root / "test-host" / "vendor" / "autoload.php"):
                    err.write(
                        "tools/dev: test-host/vendor is not installed.\n"
                        "Run: ./tools/dev bootstrap --for=php\n"
                    )
                    return 1
                phpstan_bin = dev_ctx.repo_root / "tools" / "ci" / "phpstan" / "vendor" / "bin" / "phpstan"
                if not dev_ctx.is_file(phpstan_bin):
                    err.write(
                        "tools/dev: PHPStan is not installed at tools/ci/phpstan/vendor/bin/phpstan.\n"
                        "Run: ./tools/dev bootstrap --for=php\n"
                    )
                    return 1
            return _execute_actions(dev_ctx, actions, dry_run=dry, stdout=out, stderr=err)

        if subcommand == "phpstan":
            kept, local_dry = _strip_local_dry_run(sub_args)
            dry = global_dry_run or local_dry
            actions = _phpstan_actions(dev_ctx, kept)
            if not dry:
                if not dev_ctx.is_file(dev_ctx.repo_root / "test-host" / "vendor" / "autoload.php"):
                    err.write(
                        "tools/dev: test-host/vendor is not installed.\n"
                        "Run: ./tools/dev bootstrap --for=php\n"
                    )
                    return 1
                phpstan_bin = dev_ctx.repo_root / "tools" / "ci" / "phpstan" / "vendor" / "bin" / "phpstan"
                if not dev_ctx.is_file(phpstan_bin):
                    err.write(
                        "tools/dev: PHPStan is not installed at tools/ci/phpstan/vendor/bin/phpstan.\n"
                        "Run: ./tools/dev bootstrap --for=php\n"
                    )
                    return 1
            return _execute_actions(dev_ctx, actions, dry_run=dry, stdout=out, stderr=err)

        if subcommand == "mago":
            actions, local_dry, target_cwd = _plan_mago(dev_ctx, sub_args)
            dry = global_dry_run or local_dry
            if not dry:
                if not dev_ctx.which("mago"):
                    pin = _read_mago_version(dev_ctx, target_cwd / "mago.toml") or _read_mago_version(
                        dev_ctx, dev_ctx.repo_root / "mago.toml"
                    )
                    pin_note = f" (mago.toml pins {pin})" if pin else ""
                    err.write(
                        f"tools/dev: mago is not installed{pin_note}.\n"
                        "Install Mago: https://mago.carthage.software/guide/getting-started/installation\n"
                    )
                    return 1
                config_file = target_cwd / "mago.toml"
                if not dev_ctx.is_file(config_file):
                    rel_cfg = config_file.relative_to(dev_ctx.repo_root).as_posix()
                    err.write(f"tools/dev: {rel_cfg} not found.\n")
                    return 1
            return _execute_actions(dev_ctx, actions, dry_run=dry, stdout=out, stderr=err)

        if subcommand == "mate":
            spec, via_docker = _plan_mate(dev_ctx, sub_args)
            if global_dry_run:
                out.write(format_command(spec, dev_ctx.repo_root) + "\n")
                return 0
            if not via_docker and not dev_ctx.is_file(dev_ctx.repo_root / "test-host" / "vendor" / "bin" / "mate"):
                err.write(
                    "tools/dev: test-host Docker container is not running and test-host/vendor/bin/mate is not installed.\n"
                    "Start Docker with ./tools/dev up or install native deps with ./tools/dev bootstrap --for=php.\n"
                )
                return 1
            return dev_ctx.run_command(spec, dev_ctx.env)

        if subcommand == "lint-kit":
            kept, local_dry = _strip_local_dry_run(sub_args)
            if kept:
                raise ValueError(f"Unknown argument(s) for lint-kit: {' '.join(kept)}")
            dry = global_dry_run or local_dry
            kit_lint_bin = dev_ctx.repo_root / "test-host" / "vendor" / "bin" / "ux-toolkit-kit-lint"
            kit_debug_bin = dev_ctx.repo_root / "test-host" / "vendor" / "bin" / "ux-toolkit-kit-debug"
            if dry:
                dry_actions: list[Action] = [
                    CommandSpec(argv=("python3", "-I", "-S", "-B", "tools/check_kit_archive.py"), cwd=dev_ctx.repo_root),
                    CommandSpec(
                        argv=("test-host/vendor/bin/ux-toolkit-kit-lint", "<temp-archive>"),
                        cwd=dev_ctx.repo_root,
                        display=(
                            'tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" '
                            '&& test-host/vendor/bin/ux-toolkit-kit-lint "$tmp" && rm -rf "$tmp"'
                        ),
                    ),
                    CommandSpec(argv=("test-host/vendor/bin/ux-toolkit-kit-debug", "."), cwd=dev_ctx.repo_root),
                ]
                return _execute_actions(dev_ctx, dry_actions, dry_run=True, stdout=out, stderr=err)
            if not dev_ctx.is_file(kit_lint_bin) or not dev_ctx.is_file(kit_debug_bin):
                err.write(
                    "tools/dev: test-host/vendor/bin/ux-toolkit-kit-lint is not installed.\n"
                    "Run: ./tools/dev bootstrap --for=recipe\n"
                )
                return 1
            rc = _execute_actions(
                dev_ctx,
                [CommandSpec(argv=("python3", "-I", "-S", "-B", "tools/check_kit_archive.py"), cwd=dev_ctx.repo_root)],
                dry_run=False,
                stdout=out,
                stderr=err,
            )
            if rc != 0:
                return rc
            with tempfile.TemporaryDirectory(prefix="uxor-lint-kit-") as tmp_dir:
                archive_path = Path(tmp_dir) / "kit.tar"
                extract_dir = Path(tmp_dir) / "kit"
                extract_dir.mkdir()
                rc = _execute_actions(
                    dev_ctx,
                    [
                        CommandSpec(
                            argv=("git", "archive", "--format=tar", "-o", str(archive_path), "HEAD"),
                            cwd=dev_ctx.repo_root,
                        ),
                        CommandSpec(
                            argv=("tar", "-xf", str(archive_path), "-C", str(extract_dir)),
                            cwd=dev_ctx.repo_root,
                        ),
                        CommandSpec(
                            argv=("test-host/vendor/bin/ux-toolkit-kit-lint", str(extract_dir)),
                            cwd=dev_ctx.repo_root,
                        ),
                    ],
                    dry_run=False,
                    stdout=out,
                    stderr=err,
                )
                if rc != 0:
                    return rc
            return _execute_actions(
                dev_ctx,
                [CommandSpec(argv=("test-host/vendor/bin/ux-toolkit-kit-debug", "."), cwd=dev_ctx.repo_root)],
                dry_run=False,
                stdout=out,
                stderr=err,
            )

        if subcommand == "site":
            actions, local_dry, out_dir = _plan_site(dev_ctx, sub_args)
            dry = global_dry_run or local_dry
            if dry:
                return _execute_actions(dev_ctx, actions, dry_run=True, stdout=out, stderr=err)
            if not dev_ctx.is_file(dev_ctx.repo_root / "website" / "vendor" / "bin" / "phpunit"):
                err.write(
                    "tools/dev: website/vendor/bin/phpunit is not installed.\n"
                    "Run: ./tools/dev bootstrap --for=docs\n"
                )
                return 1
            if out_dir is not None:
                return _execute_actions(dev_ctx, actions, dry_run=False, stdout=out, stderr=err)
            with tempfile.TemporaryDirectory(prefix="uxor-site-") as tmp_dir:
                resolved_actions: list[Action] = [
                    actions[0],
                    actions[1],
                    CommandSpec(
                        argv=("bash", "tools/build-static.sh", tmp_dir, "--website-only", f"--base-path={_DEFAULT_SITE_BASE_PATH}"),
                        cwd=dev_ctx.repo_root,
                    ),
                ]
                return _execute_actions(dev_ctx, resolved_actions, dry_run=False, stdout=out, stderr=err)

        if subcommand == "e2e":
            kept, local_dry = _strip_local_dry_run(sub_args)
            dry = global_dry_run or local_dry
            spec = CommandSpec(argv=("npx", "--no-install", "playwright", "test", *kept), cwd=dev_ctx.repo_root)
            if dry:
                out.write(format_command(spec, dev_ctx.repo_root) + "\n")
                return 0
            if not dev_ctx.is_file(dev_ctx.repo_root / "node_modules" / "@playwright" / "test" / "package.json"):
                err.write(
                    "tools/dev: Playwright dependencies are not installed in node_modules/.\n"
                    "Run: ./tools/dev bootstrap --for=e2e\n"
                )
                return 1
            return dev_ctx.run_command(spec, dev_ctx.env)

        if subcommand == "hooks":
            return _handle_hooks(dev_ctx, sub_args, global_dry_run=global_dry_run, stdout=out, stderr=err)

    except ValueError as exc:
        err.write(f"tools/dev: {exc}\n\n{_usage()}")
        return 64

    return 0
