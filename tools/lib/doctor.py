"""Read-only environment diagnostics for UXor contributors and agents.

Pure stdlib port backing the thin ``./tools/doctor`` CLI adapter. Never writes
files, runs installs, or mutates containers.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

from tools.lib.config import load_project_config, parse_minor_version
from tools.lib.kit import REPO_ROOT, dumps_strict_json

_PROJECT_CONFIG = load_project_config(REPO_ROOT)
_TOOLCHAIN = _PROJECT_CONFIG["toolchain"]
DEFAULT_TEST_HOST_PORT: str = str(_PROJECT_CONFIG["ports"]["testHost"])

TRACKS: tuple[str, ...] = ("docs", "recipe", "php", "e2e", "all")
MIN_PYTHON: tuple[int, int] = (3, 10)
MIN_PHP: tuple[int, int] = parse_minor_version(_TOOLCHAIN["phpMin"])
MIN_NODE_MAJOR: int = _TOOLCHAIN["nodeMajor"]

DOCS_PHP_EXTENSIONS: tuple[str, ...] = ("dom", "intl", "mbstring")
FULL_PHP_EXTENSIONS: tuple[str, ...] = ("ctype", "dom", "iconv", "intl", "mbstring")

_SEMVER_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_MAGO_VERSION_RE = re.compile(r'^\s*version\s*=\s*"([^"]+)"', re.MULTILINE)
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class HttpProbeResult:
    ok: bool
    status: int | None = None
    error: str = ""


@dataclass(frozen=True)
class CheckResult:
    id: str
    label: str
    status: str  # "ok" | "missing" | "warn"
    required: bool
    detail: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status,
            "required": self.required,
            "detail": self.detail,
            "fix": self.fix,
        }


def _default_run_cmd(argv: Sequence[str], timeout: float = 5.0) -> CommandResult:
    try:
        proc = subprocess.run(
            list(argv),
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


def _parse_and_redact_http_url(raw_url: str) -> tuple[str | None, str | None]:
    """Validate an HTTP(S) URL, reject embedded userinfo, and strip query/fragment.

    Returns ``(redacted_url, error)`` where ``redacted_url`` is formatted strictly as
    ``<scheme>://<host>[:<port>][<path>]`` (without userinfo, params, query, or fragment).
    Never echoes the raw URL or any credentials in ``error``.
    """
    cleaned = raw_url.strip()
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        return None, "invalid HTTP(S) URL (control characters are not allowed)"
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        return None, "invalid HTTP(S) URL (expected http:// or https://)"
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None, "embedded credentials (userinfo) are not allowed in URL"
    try:
        port = parsed.port
    except ValueError:
        return None, "invalid port in HTTP(S) URL"
    hostname = parsed.hostname
    if not hostname:
        return None, "missing host in HTTP(S) URL"
    host = f"[{hostname}]" if (":" in hostname and not hostname.startswith("[")) else hostname
    netloc = f"{host}:{port}" if port is not None else host
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{netloc}{path}", None


def _default_probe_http(url: str, timeout: float = 2.0) -> HttpProbeResult:
    clean_url, url_error = _parse_and_redact_http_url(url)
    if url_error or clean_url is None:
        return HttpProbeResult(ok=False, error=url_error or "invalid HTTP(S) URL")

    parsed = urlparse(clean_url)
    ssl_context: ssl.SSLContext | None = None
    if parsed.scheme == "https" and parsed.hostname in _LOOPBACK_HOSTS:
        # Caddy's local dev certificate for https://localhost is self-signed.
        ssl_context = ssl._create_unverified_context()

    request = Request(clean_url, method="GET", headers={"User-Agent": "uxor-doctor"})
    try:
        with urlopen(request, timeout=timeout, context=ssl_context) as response:
            code = getattr(response, "status", None) or response.getcode()
            return HttpProbeResult(ok=200 <= int(code) < 400, status=int(code))
    except HTTPError as exc:
        return HttpProbeResult(ok=200 <= exc.code < 400, status=exc.code, error=f"HTTP {exc.code}")
    except (URLError, OSError, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        return HttpProbeResult(ok=False, error=str(reason))


def _default_which(name: str) -> str | None:
    return shutil.which(name)


def _default_is_file(path: Path) -> bool:
    return path.is_file()


def _default_glob_files(directory: Path, pattern: str) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.glob(pattern) if p.is_file())


def _default_read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


@dataclass
class ProbeContext:
    repo_root: Path = REPO_ROOT
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    python_version: tuple[int, int, int] = field(
        default_factory=lambda: (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
    )
    which: Callable[[str], str | None] = _default_which
    run_cmd: Callable[[Sequence[str], float], CommandResult] = _default_run_cmd
    probe_http: Callable[[str, float], HttpProbeResult] = _default_probe_http
    is_file: Callable[[Path], bool] = _default_is_file
    glob_files: Callable[[Path, str], list[Path]] = _default_glob_files
    read_text: Callable[[Path], str | None] = _default_read_text


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.search(text)
    if not match:
        return None
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch)


def _format_version(ver: tuple[int, int, int]) -> str:
    return f"{ver[0]}.{ver[1]}.{ver[2]}"


def _first_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _read_mago_pinned_version(ctx: ProbeContext) -> str | None:
    content = ctx.read_text(ctx.repo_root / "mago.toml")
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


def _check_python(ctx: ProbeContext) -> CheckResult:
    ver = ctx.python_version
    ver_str = _format_version(ver)
    if (ver[0], ver[1]) >= MIN_PYTHON:
        return CheckResult(
            id="python",
            label="Python 3",
            status="ok",
            required=True,
            detail=f"Python {ver_str}",
            fix=None,
        )
    return CheckResult(
        id="python",
        label="Python 3",
        status="missing",
        required=True,
        detail=f"Python {ver_str} (requires >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]})",
        fix=f"Install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+",
    )


def _check_php(ctx: ProbeContext) -> tuple[CheckResult, bool]:
    if not ctx.which("php"):
        return (
            CheckResult(
                id="php",
                label="PHP 8.4+",
                status="missing",
                required=True,
                detail="php not found in PATH",
                fix="Install PHP 8.4+ with ctype, dom, iconv, intl, and mbstring extensions",
            ),
            False,
        )
    res = ctx.run_cmd(["php", "-r", "echo PHP_VERSION;"], 5.0)
    raw = _first_line(res.stdout) or _first_line(res.stderr)
    ver = parse_version(raw) if res.returncode == 0 else None
    if ver is None:
        return (
            CheckResult(
                id="php",
                label="PHP 8.4+",
                status="missing",
                required=True,
                detail=f"could not determine PHP version ({raw or f'exit {res.returncode}'})",
                fix="Install PHP 8.4+ (see CONTRIBUTING.md#setup)",
            ),
            False,
        )
    if (ver[0], ver[1]) < MIN_PHP:
        return (
            CheckResult(
                id="php",
                label="PHP 8.4+",
                status="missing",
                required=True,
                detail=f"PHP {_format_version(ver)} (requires >= {MIN_PHP[0]}.{MIN_PHP[1]})",
                fix="Upgrade to PHP 8.4+ (see CONTRIBUTING.md#setup)",
            ),
            True,
        )
    return (
        CheckResult(
            id="php",
            label="PHP 8.4+",
            status="ok",
            required=True,
            detail=f"PHP {_format_version(ver)}",
            fix=None,
        ),
        True,
    )


def _check_php_extensions(ctx: ProbeContext, required_exts: Sequence[str], php_present: bool) -> CheckResult:
    if not php_present:
        return CheckResult(
            id="php-extensions",
            label="PHP extensions",
            status="missing",
            required=True,
            detail="PHP is not available to inspect loaded extensions",
            fix=f"Install PHP 8.4+ with extensions: {', '.join(required_exts)}",
        )
    res = ctx.run_cmd(["php", "-m"], 5.0)
    if res.returncode != 0:
        return CheckResult(
            id="php-extensions",
            label="PHP extensions",
            status="missing",
            required=True,
            detail=f"php -m failed (exit {res.returncode})",
            fix=f"Ensure PHP extensions are enabled: {', '.join(required_exts)}",
        )
    loaded = {
        line.strip().lower()
        for line in res.stdout.splitlines()
        if line.strip() and not line.strip().startswith("[")
    }
    missing = [ext for ext in required_exts if ext.lower() not in loaded]
    if missing:
        return CheckResult(
            id="php-extensions",
            label="PHP extensions",
            status="missing",
            required=True,
            detail=f"missing PHP extensions: {', '.join(missing)}",
            fix=f"Install/enable PHP extensions: {', '.join(missing)}",
        )
    return CheckResult(
        id="php-extensions",
        label="PHP extensions",
        status="ok",
        required=True,
        detail=", ".join(required_exts),
        fix=None,
    )


def _check_composer(ctx: ProbeContext) -> CheckResult:
    if not ctx.which("composer"):
        return CheckResult(
            id="composer",
            label="Composer",
            status="missing",
            required=True,
            detail="composer not found in PATH",
            fix="Install Composer 2 (https://getcomposer.org/download/)",
        )
    res = ctx.run_cmd(["composer", "--version", "--no-ansi"], 5.0)
    line = _first_line(res.stdout) or _first_line(res.stderr)
    if res.returncode != 0:
        return CheckResult(
            id="composer",
            label="Composer",
            status="missing",
            required=True,
            detail=f"composer --version failed ({line or f'exit {res.returncode}'})",
            fix="Reinstall Composer 2 (https://getcomposer.org/download/)",
        )
    ver = parse_version(line)
    detail = f"Composer {_format_version(ver)}" if ver else line
    return CheckResult(
        id="composer",
        label="Composer",
        status="ok",
        required=True,
        detail=detail,
        fix=None,
    )


def _check_website_vendor(ctx: ProbeContext) -> CheckResult:
    autoload = ctx.repo_root / "website" / "vendor" / "autoload.php"
    if ctx.is_file(autoload):
        return CheckResult(
            id="website-vendor",
            label="website/vendor",
            status="ok",
            required=True,
            detail="website/vendor/autoload.php present",
            fix=None,
        )
    return CheckResult(
        id="website-vendor",
        label="website/vendor",
        status="missing",
        required=True,
        detail="website/vendor/autoload.php not found",
        fix="./tools/dev bootstrap --for=docs",
    )


def _check_test_host_vendor(ctx: ProbeContext) -> CheckResult:
    autoload = ctx.repo_root / "test-host" / "vendor" / "autoload.php"
    if ctx.is_file(autoload):
        return CheckResult(
            id="test-host-vendor",
            label="test-host/vendor",
            status="ok",
            required=True,
            detail="test-host/vendor/autoload.php present",
            fix=None,
        )
    return CheckResult(
        id="test-host-vendor",
        label="test-host/vendor",
        status="missing",
        required=True,
        detail="test-host/vendor/autoload.php not found",
        fix="./tools/dev bootstrap --for=recipe",
    )


def _check_tailwind_build(ctx: ProbeContext) -> CheckResult:
    tailwind_dir = ctx.repo_root / "test-host" / "var" / "tailwind"
    primary = tailwind_dir / "toolkit-fixtures.built.css"
    if ctx.is_file(primary):
        return CheckResult(
            id="tailwind-build",
            label="Tailwind CSS build",
            status="ok",
            required=False,
            detail="test-host/var/tailwind/toolkit-fixtures.built.css present",
            fix=None,
        )
    built_files = ctx.glob_files(tailwind_dir, "*.built.css")
    if built_files:
        return CheckResult(
            id="tailwind-build",
            label="Tailwind CSS build",
            status="ok",
            required=False,
            detail=f"{len(built_files)} built stylesheet(s) in test-host/var/tailwind/",
            fix=None,
        )
    return CheckResult(
        id="tailwind-build",
        label="Tailwind CSS build",
        status="warn",
        required=False,
        detail="test-host/var/tailwind/toolkit-fixtures.built.css not built locally (optional when using Docker)",
        fix="(cd test-host && php bin/console tailwind:build)",
    )


def _check_phpstan_vendor(ctx: ProbeContext, *, required: bool) -> CheckResult:
    binary = ctx.repo_root / "tools" / "ci" / "phpstan" / "vendor" / "bin" / "phpstan"
    if ctx.is_file(binary):
        return CheckResult(
            id="phpstan-vendor",
            label="tools/ci/phpstan/vendor",
            status="ok",
            required=required,
            detail="tools/ci/phpstan/vendor/bin/phpstan present",
            fix=None,
        )
    return CheckResult(
        id="phpstan-vendor",
        label="tools/ci/phpstan/vendor",
        status="missing" if required else "warn",
        required=required,
        detail="tools/ci/phpstan/vendor/bin/phpstan not found",
        fix="./tools/dev bootstrap --for=php",
    )


def _check_docker(ctx: ProbeContext) -> tuple[CheckResult, bool]:
    if not ctx.which("docker"):
        return (
            CheckResult(
                id="docker",
                label="Docker Engine",
                status="missing",
                required=True,
                detail="docker not found in PATH",
                fix="Install Docker Engine or Docker Desktop (https://docs.docker.com/get-docker/)",
            ),
            False,
        )
    info = ctx.run_cmd(["docker", "info", "--format", "{{.ServerVersion}}"], 5.0)
    if info.returncode != 0:
        err = _first_line(info.stderr) or f"exit {info.returncode}"
        return (
            CheckResult(
                id="docker",
                label="Docker Engine",
                status="missing",
                required=True,
                detail=f"Docker daemon unreachable ({err})",
                fix="Start Docker Engine or Docker Desktop",
            ),
            True,
        )
    server_ver = _first_line(info.stdout)
    detail = f"Docker Engine {server_ver}" if server_ver else "Docker daemon running"
    return (
        CheckResult(
            id="docker",
            label="Docker Engine",
            status="ok",
            required=True,
            detail=detail,
            fix=None,
        ),
        True,
    )


def _check_docker_compose(ctx: ProbeContext, docker_cli_present: bool) -> CheckResult:
    if not docker_cli_present:
        return CheckResult(
            id="docker-compose",
            label="Docker Compose",
            status="missing",
            required=True,
            detail="docker not found in PATH",
            fix="Install Docker with the Compose v2 plugin (docker compose)",
        )
    res = ctx.run_cmd(["docker", "compose", "version", "--short"], 5.0)
    ver_line = _first_line(res.stdout)
    if res.returncode != 0 or not ver_line:
        return CheckResult(
            id="docker-compose",
            label="Docker Compose",
            status="missing",
            required=True,
            detail="docker compose v2 plugin not available",
            fix="Install the Docker Compose v2 plugin (https://docs.docker.com/compose/install/)",
        )
    return CheckResult(
        id="docker-compose",
        label="Docker Compose",
        status="ok",
        required=True,
        detail=f"Docker Compose {ver_line}",
        fix=None,
    )


def _check_node(ctx: ProbeContext) -> CheckResult:
    if not ctx.which("node"):
        return CheckResult(
            id="node",
            label=f"Node.js {MIN_NODE_MAJOR}+",
            status="missing",
            required=True,
            detail="node not found in PATH",
            fix=f"Install Node.js {MIN_NODE_MAJOR}+ (see CONTRIBUTING.md#setup)",
        )
    res = ctx.run_cmd(["node", "--version"], 5.0)
    raw = _first_line(res.stdout) or _first_line(res.stderr)
    ver = parse_version(raw) if res.returncode == 0 else None
    if ver is None:
        return CheckResult(
            id="node",
            label=f"Node.js {MIN_NODE_MAJOR}+",
            status="missing",
            required=True,
            detail=f"could not determine Node.js version ({raw or f'exit {res.returncode}'})",
            fix=f"Install Node.js {MIN_NODE_MAJOR}+ (see CONTRIBUTING.md#setup)",
        )
    if ver[0] < MIN_NODE_MAJOR:
        return CheckResult(
            id="node",
            label=f"Node.js {MIN_NODE_MAJOR}+",
            status="missing",
            required=True,
            detail=f"Node v{_format_version(ver)} (requires Node {MIN_NODE_MAJOR}+)",
            fix=f"Upgrade to Node.js {MIN_NODE_MAJOR}+ (see CONTRIBUTING.md#setup)",
        )
    return CheckResult(
        id="node",
        label=f"Node.js {MIN_NODE_MAJOR}+",
        status="ok",
        required=True,
        detail=f"Node v{_format_version(ver)}",
        fix=None,
    )


def _check_node_modules(ctx: ProbeContext) -> CheckResult:
    pw_pkg = ctx.repo_root / "node_modules" / "@playwright" / "test" / "package.json"
    if ctx.is_file(pw_pkg):
        return CheckResult(
            id="node-modules",
            label="node_modules",
            status="ok",
            required=True,
            detail="node_modules/@playwright/test present",
            fix=None,
        )
    return CheckResult(
        id="node-modules",
        label="node_modules",
        status="missing",
        required=True,
        detail="node_modules/@playwright/test not found",
        fix="./tools/dev bootstrap --for=e2e",
    )


def _valid_port(raw: str) -> str | None:
    cleaned = raw.strip()
    if cleaned.isdigit() and 1 <= int(cleaned) <= 65535:
        return cleaned
    return None


def _candidate_test_host_urls(env: Mapping[str, str]) -> tuple[list[str], bool]:
    explicit = (env.get("TEST_HOST_URL") or "").strip()
    if explicit:
        return [explicit], True

    candidates: list[str] = []
    https_port = _valid_port(env.get("HTTPS_PORT") or "")
    if https_port and https_port != "443":
        candidates.append(f"https://localhost:{https_port}")
    else:
        candidates.append("https://localhost")

    http_port = _valid_port(env.get("HTTP_PORT") or "")
    if http_port:
        candidates.append(f"http://127.0.0.1:{http_port}")

    native_port = _valid_port(env.get("TEST_HOST_PORT") or "") or DEFAULT_TEST_HOST_PORT
    candidates.append(f"http://127.0.0.1:{native_port}")

    deduped: list[str] = []
    for url in candidates:
        if url not in deduped:
            deduped.append(url)
    return deduped, False


def _check_test_host_reachable(ctx: ProbeContext) -> CheckResult:
    raw_urls, explicit = _candidate_test_host_urls(ctx.env)
    sanitized_urls: list[str] = []
    for raw_url in raw_urls:
        redacted, url_error = _parse_and_redact_http_url(raw_url)
        if url_error or redacted is None:
            if explicit:
                return CheckResult(
                    id="test-host-reachable",
                    label="Test host reachability",
                    status="missing",
                    required=True,
                    detail=f"TEST_HOST_URL is invalid: {url_error}",
                    fix=f"Set TEST_HOST_URL to an http(s) URL without credentials (e.g. https://localhost or http://127.0.0.1:{DEFAULT_TEST_HOST_PORT})",
                )
            continue
        sanitized_urls.append(redacted)

    last_error = ""
    for base_url in sanitized_urls:
        probe_url = f"{base_url}/lab/autocomplete"
        res = ctx.probe_http(probe_url, 2.0)
        if res.ok:
            status_note = f"HTTP {res.status}" if res.status is not None else "reachable"
            return CheckResult(
                id="test-host-reachable",
                label="Test host reachability",
                status="ok",
                required=explicit,
                detail=f"reachable at {base_url} ({status_note})",
                fix=None,
            )
        last_error = res.error or (f"HTTP {res.status}" if res.status is not None else "unreachable")

    if explicit:
        return CheckResult(
            id="test-host-reachable",
            label="Test host reachability",
            status="missing",
            required=True,
            detail=f"TEST_HOST_URL {sanitized_urls[0]} is not reachable ({last_error})",
            fix="./tools/dev up",
        )
    return CheckResult(
        id="test-host-reachable",
        label="Test host reachability",
        status="warn",
        required=False,
        detail=f"no running test host on {', '.join(sanitized_urls)} (Playwright can start PHP automatically, or use Docker)",
        fix="./tools/dev up",
    )


def _check_optional_binary(
    ctx: ProbeContext,
    *,
    check_id: str,
    label: str,
    binary: str,
    version_args: Sequence[str],
    fix: str,
    version_transform: Callable[[str], str] | None = None,
    extra_missing_note: str = "",
) -> CheckResult:
    if not ctx.which(binary):
        detail = f"{binary} not found in PATH"
        if extra_missing_note:
            detail = f"{detail} ({extra_missing_note})"
        return CheckResult(
            id=check_id,
            label=label,
            status="warn",
            required=False,
            detail=detail,
            fix=fix,
        )
    res = ctx.run_cmd([binary, *version_args], 5.0)
    raw = _first_line(res.stdout) or _first_line(res.stderr)
    if res.returncode != 0:
        return CheckResult(
            id=check_id,
            label=label,
            status="warn",
            required=False,
            detail=f"{binary} returned exit {res.returncode}",
            fix=fix,
        )
    detail = version_transform(res.stdout) if version_transform else (raw or binary)
    return CheckResult(
        id=check_id,
        label=label,
        status="ok",
        required=False,
        detail=detail,
        fix=None,
    )


def _shellcheck_version(stdout: str) -> str:
    for line in stdout.splitlines():
        if line.lower().startswith("version:"):
            return f"shellcheck {line.split(':', 1)[1].strip()}"
    return _first_line(stdout) or "shellcheck"


def _check_serena(ctx: ProbeContext) -> CheckResult:
    serena_bin = ctx.which("serena")
    uvx_bin = ctx.which("uvx")
    config_candidates = (
        ".serena/project.yml",
        ".mcp.json",
        ".claude/settings.local.json",
        ".codex/config.toml",
        ".cursor/mcp.json",
        ".agents/plugins/uxor-local/mcp_config.json",
    )
    configs = [rel for rel in config_candidates if ctx.is_file(ctx.repo_root / rel)]

    found_tools: list[str] = []
    if serena_bin:
        found_tools.append("serena")
    if uvx_bin:
        found_tools.append("uvx")

    if found_tools:
        detail = " + ".join(found_tools) + " available"
        if configs:
            detail += f" (config: {', '.join(configs)})"
        return CheckResult(
            id="serena",
            label="Serena (MCP / uvx)",
            status="ok",
            required=False,
            detail=detail,
            fix=None,
        )
    detail = "neither serena nor uvx found in PATH"
    if configs:
        detail += f" (config present: {', '.join(configs)})"
    return CheckResult(
        id="serena",
        label="Serena (MCP / uvx)",
        status="warn",
        required=False,
        detail=detail,
        fix="Install uv (https://docs.astral.sh/uv/) to run Serena via uvx",
    )


def run_doctor(track: str = "all", ctx: ProbeContext | None = None) -> dict[str, Any]:
    """Run read-only environment probes for ``track`` and return the structured report."""
    if track not in TRACKS:
        raise ValueError(f"Unknown track {track!r}; expected one of: {', '.join(TRACKS)}")
    probe = ctx if ctx is not None else ProbeContext()
    checks: list[CheckResult] = []

    checks.append(_check_python(probe))

    if track in ("docs", "recipe", "php", "all"):
        php_result, php_present = _check_php(probe)
        checks.append(php_result)
        exts = DOCS_PHP_EXTENSIONS if track == "docs" else FULL_PHP_EXTENSIONS
        checks.append(_check_php_extensions(probe, exts, php_present))
        checks.append(_check_composer(probe))

    if track in ("docs", "all"):
        checks.append(_check_website_vendor(probe))

    if track in ("recipe", "php", "all"):
        checks.append(_check_test_host_vendor(probe))
        checks.append(_check_tailwind_build(probe))
        checks.append(_check_phpstan_vendor(probe, required=(track in ("php", "all"))))

    if track in ("e2e", "all"):
        docker_result, docker_cli_present = _check_docker(probe)
        checks.append(docker_result)
        checks.append(_check_docker_compose(probe, docker_cli_present))
        checks.append(_check_node(probe))
        checks.append(_check_node_modules(probe))
        checks.append(_check_test_host_reachable(probe))

    # Optional contributor tools (always reported with required=False, never failing exit code).
    checks.append(
        _check_optional_binary(
            probe,
            check_id="jq",
            label="jq",
            binary="jq",
            version_args=["--version"],
            fix="Install jq (e.g. apt install jq / brew install jq)",
        )
    )
    checks.append(
        _check_optional_binary(
            probe,
            check_id="shellcheck",
            label="ShellCheck",
            binary="shellcheck",
            version_args=["--version"],
            fix="Install shellcheck (e.g. apt install shellcheck / brew install shellcheck)",
            version_transform=_shellcheck_version,
        )
    )
    checks.append(
        _check_optional_binary(
            probe,
            check_id="actionlint",
            label="actionlint",
            binary="actionlint",
            version_args=["--version"],
            fix="Install actionlint (https://github.com/rhysd/actionlint)",
        )
    )
    mago_pin = _read_mago_pinned_version(probe)
    mago_note = f"mago.toml pins {mago_pin}" if mago_pin else ""
    checks.append(
        _check_optional_binary(
            probe,
            check_id="mago",
            label="Mago",
            binary="mago",
            version_args=["--version"],
            fix="Install Mago (https://mago.carthage.software/guide/getting-started/installation)",
            extra_missing_note=mago_note,
        )
    )
    checks.append(_check_serena(probe))

    ok = all(item.status != "missing" for item in checks if item.required)
    return {
        "ok": ok,
        "track": track,
        "checks": [item.to_dict() for item in checks],
    }


def _render_group(title: str, items: Sequence[Mapping[str, Any]]) -> list[str]:
    if not items:
        return []
    label_width = max(len("Check"), *(len(str(item["label"])) for item in items))
    status_width = max(len("Status"), *(len(str(item["status"]).upper()) for item in items))
    lines = [
        title,
        f"  {'Check':<{label_width}}  {'Status':<{status_width}}  Detail",
        f"  {'-' * label_width}  {'-' * status_width}  {'-' * 6}",
    ]
    for item in items:
        badge = str(item["status"]).upper()
        lines.append(f"  {item['label']:<{label_width}}  {badge:<{status_width}}  {item['detail']}")
    return lines


def format_human_report(report: Mapping[str, Any]) -> str:
    """Format a grouped table and copy-paste fixes for missing/warn items."""
    track = str(report["track"])
    checks: Sequence[Mapping[str, Any]] = report["checks"]
    required_checks = [item for item in checks if item["required"]]
    optional_checks = [item for item in checks if not item["required"]]

    sections: list[str] = [f"UXor doctor (track: {track})"]

    req_lines = _render_group("Required checks", required_checks)
    if req_lines:
        sections.append("\n".join(req_lines))

    opt_lines = _render_group("Optional checks", optional_checks)
    if opt_lines:
        sections.append("\n".join(opt_lines))

    fixes = [item for item in checks if item["status"] in ("missing", "warn") and item.get("fix")]
    if fixes:
        bootstrap_prefix = "./tools/dev bootstrap --for="
        missing_bootstraps = [
            item for item in fixes if item["status"] == "missing" and str(item["fix"]).startswith(bootstrap_prefix)
        ]
        collapsed_bootstrap = len(missing_bootstraps) > 1
        fix_lines = ["Suggested fixes"]
        if collapsed_bootstrap:
            labels = ", ".join(str(item["label"]) for item in missing_bootstraps)
            fix_lines.append(f"  [MISSING] {labels}:")
            fix_lines.append(f"    ./tools/dev bootstrap --for={track}")
        for item in fixes:
            if collapsed_bootstrap and item in missing_bootstraps:
                continue
            badge = str(item["status"]).upper()
            fix_lines.append(f"  [{badge}] {item['label']}:")
            fix_lines.append(f"    {item['fix']}")
        sections.append("\n".join(fix_lines))

    missing_required = sum(1 for item in required_checks if item["status"] == "missing")
    if missing_required == 0:
        sections.append(f'Result: all required checks passed for track "{track}".')
    else:
        sections.append(f'Result: {missing_required} required check(s) missing for track "{track}".')

    return "\n\n".join(sections) + "\n"


def _usage() -> str:
    return (
        "Usage: tools/doctor [--for=docs|recipe|php|e2e|all] [--json]\n"
        "\n"
        "Read-only environment probe for UXor contributor tracks.\n"
        "\n"
        "Options:\n"
        "  --for <track>   Check track: docs, recipe, php, e2e, or all (default: all)\n"
        "  --json          Print machine-readable JSON to stdout\n"
        "  -h, --help      Show this help message\n"
    )


def parse_args(argv: Sequence[str]) -> tuple[str, bool, bool]:
    """Parse CLI args into ``(track, as_json, show_help)`` or raise ``ValueError``."""
    track = "all"
    as_json = False
    idx = 0
    args = list(argv)
    while idx < len(args):
        arg = args[idx]
        if arg in ("-h", "--help"):
            return (track, as_json, True)
        if arg == "--json":
            as_json = True
        elif arg == "--for":
            if idx + 1 >= len(args):
                raise ValueError("Missing value for --for <track>.")
            track = args[idx + 1]
            idx += 1
        elif arg.startswith("--for="):
            track = arg.split("=", 1)[1]
        else:
            raise ValueError(f"Unknown option: {arg}")
        idx += 1

    if track not in TRACKS:
        raise ValueError(f"Invalid --for track {track!r} (expected one of: {', '.join(TRACKS)}).")
    return (track, as_json, False)


def main(
    argv: Sequence[str] | None = None,
    *,
    ctx: ProbeContext | None = None,
    stdout: Any = None,
    stderr: Any = None,
) -> int:
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    try:
        track, as_json, show_help = parse_args(sys.argv[1:] if argv is None else argv)
    except ValueError as exc:
        err.write(f"tools/doctor: {exc}\n\n{_usage()}")
        return 64

    if show_help:
        out.write(_usage())
        return 0

    report = run_doctor(track=track, ctx=ctx)
    if as_json:
        out.write(dumps_strict_json(report, indent=2) + "\n")
    else:
        out.write(format_human_report(report))

    return 0 if report["ok"] else 1
