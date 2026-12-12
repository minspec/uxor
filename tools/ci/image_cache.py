#!/usr/bin/env python3
"""Content-addressed GHCR prebuilt dev image and digest-verified Playwright mirror helper.

Pure Python 3 stdlib (runs under `python3 -I -S -B` with zero third-party or Node dependencies):

  dev-tag           --root <dir>
  pull-dev          --root <dir> (--cache-image <ghcr-repo> | --repo <owner/repo>)
                    [--target-tag app-php-dev] [--platform linux/amd64] [--github-output <file>]
  mirror-playwright --root <dir> (--cache-image <ghcr-repo> | --repo <owner/repo>)
  pull-playwright   --root <dir> [--cache-image <ghcr-repo> | --repo <owner/repo>]
                    [--retries 2] [--retry-delay 10]
  resolve-playwright --root <dir> [--cache-image <ghcr-repo> | --repo <owner/repo>]

Test: python3 -I -B -m unittest tools/tests/test_image_cache.py
"""

from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from typing import Any

PLAYWRIGHT_UPSTREAM = "mcr.microsoft.com/playwright"
PLAYWRIGHT_PIN_FILE = "config/ci/playwright-image.json"
_LEGACY_PLAYWRIGHT_PIN_FILE = "tools/playwright-image.json"
DEV_DOCKERFILE = "test-host/Dockerfile"
DEV_COMPOSE_FILES: tuple[str, ...] = (
    "test-host/compose.yaml",
    "test-host/compose.override.yaml",
)
DEV_FRANKENPHP_DIR = "test-host/frankenphp"
DEFAULT_DEV_TARGET_TAG = "app-php-dev"
DEFAULT_DEV_PLATFORM = "linux/amd64"

_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z", re.ASCII)
_CACHE_IMAGE_RE = re.compile(r"^ghcr\.io/[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*\Z", re.ASCII)
_PLAYWRIGHT_PIN_RE = re.compile(
    r"^mcr\.microsoft\.com/playwright:v([^:@]+)-noble@(sha256:[0-9a-f]{64})\Z",
    re.ASCII,
)
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}\Z", re.ASCII)
_TARGET_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_.-]+)?\Z", re.ASCII)
_PLATFORM_RE = re.compile(r"^[a-z0-9]+/[a-z0-9]+(?:/[a-z0-9]+)?\Z", re.ASCII)

CommandRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]
Sleeper = Callable[[float], None]


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _is_within_root(path: str, root_real: str) -> bool:
    return path == root_real or path.startswith(root_real + os.sep)


def _regular_file(root: Path, rel_path: str) -> Path:
    root_real = os.path.realpath(root)
    candidate = root / rel_path
    try:
        info = os.lstat(candidate)
    except OSError as error:
        raise ValueError(f"missing required input file: {rel_path}") from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise ValueError(f"input must be a regular non-symlink file: {rel_path}")
    real = os.path.realpath(candidate)
    if not _is_within_root(real, root_real):
        raise ValueError(f"input escapes repository root: {rel_path}")
    return Path(real)


def _default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def cache_image_for_repo(repo: str) -> str:
    """Return the canonical GHCR cache repository for `<owner>/<repo>`."""
    if not isinstance(repo, str) or _REPO_RE.fullmatch(repo) is None:
        raise ValueError(f"invalid repository name: {repo!r}")
    return validate_cache_image(f"ghcr.io/{repo.lower()}-cache")


def validate_cache_image(cache_image: str) -> str:
    """Validate that a cache image names a lowercase GHCR repository."""
    if not isinstance(cache_image, str) or _CACHE_IMAGE_RE.fullmatch(cache_image) is None:
        raise ValueError(f"invalid GHCR cache image repository: {cache_image!r}")
    return cache_image


def resolve_cache_image(*, cache_image: str | None = None, repo: str | None = None) -> str | None:
    if cache_image:
        return validate_cache_image(cache_image)
    if repo:
        return cache_image_for_repo(repo)
    return None


def _collect_dev_input_files(root: Path) -> list[tuple[str, Path]]:
    """Collect Dockerfile, Compose files, and every regular file under `test-host/frankenphp/` in sorted order."""
    root_real = os.path.realpath(root)
    files: list[tuple[str, Path]] = [
        (rel, _regular_file(root, rel))
        for rel in sorted((DEV_DOCKERFILE, *DEV_COMPOSE_FILES))
    ]

    frankenphp_dir = root / DEV_FRANKENPHP_DIR
    try:
        dir_info = os.lstat(frankenphp_dir)
    except OSError as error:
        raise ValueError(f"missing required directory: {DEV_FRANKENPHP_DIR}") from error
    if stat.S_ISLNK(dir_info.st_mode) or not stat.S_ISDIR(dir_info.st_mode):
        raise ValueError(f"input directory must not be a symlink: {DEV_FRANKENPHP_DIR}")
    if not _is_within_root(os.path.realpath(frankenphp_dir), root_real):
        raise ValueError(f"input directory escapes repository root: {DEV_FRANKENPHP_DIR}")

    discovered: list[tuple[str, Path]] = []

    def walk(directory: Path) -> None:
        with os.scandir(directory) as entries:
            sorted_entries = sorted(entries, key=lambda item: item.name)
        for entry in sorted_entries:
            entry_path = Path(entry.path)
            rel = entry_path.relative_to(root).as_posix()
            if entry.is_symlink():
                raise ValueError(f"symlink is not allowed in dev image inputs: {rel}")
            if entry.is_dir(follow_symlinks=False):
                walk(entry_path)
            elif entry.is_file(follow_symlinks=False):
                real = os.path.realpath(entry_path)
                if not _is_within_root(real, root_real):
                    raise ValueError(f"dev image input escapes repository root: {rel}")
                discovered.append((rel, Path(real)))
            else:
                raise ValueError(f"unsupported file type in dev image inputs: {rel}")

    walk(frankenphp_dir)
    if not discovered:
        raise ValueError(f"no files found under {DEV_FRANKENPHP_DIR}")
    discovered.sort(key=lambda item: item[0])
    files.extend(discovered)
    return files


def dev_image_hash(root: str | os.PathLike[str]) -> str:
    """Return the deterministic SHA-256 hex digest of `frankenphp_dev` build inputs."""
    root_path = Path(root)
    hasher = hashlib.sha256()
    for rel, real_path in _collect_dev_input_files(root_path):
        data = real_path.read_bytes()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(str(len(data)).encode("ascii"))
        hasher.update(b"\0")
        hasher.update(data)
        hasher.update(b"\n")
    return hasher.hexdigest()


def dev_image_tag(root: str | os.PathLike[str]) -> str:
    """Return the content-addressed GHCR tag `dev-<16-hex>` for `frankenphp_dev`."""
    return f"dev-{dev_image_hash(root)[:16]}"


def read_pinned_playwright(root: str | os.PathLike[str]) -> dict[str, str]:
    """Read and validate `config/ci/playwright-image.json` against `package-lock.json`."""
    root_path = Path(root)
    lock_data = _loads_strict_json(_regular_file(root_path, "package-lock.json").read_text(encoding="utf-8"))
    packages = lock_data.get("packages") if isinstance(lock_data, dict) else None
    pw_entry = packages.get("node_modules/@playwright/test") if isinstance(packages, dict) else None
    locked_version = pw_entry.get("version") if isinstance(pw_entry, dict) else None
    if not isinstance(locked_version, str) or not locked_version:
        raise ValueError("package-lock.json locks no @playwright/test version")

    pin_rel = PLAYWRIGHT_PIN_FILE
    if not (root_path / pin_rel).exists() and (root_path / _LEGACY_PLAYWRIGHT_PIN_FILE).exists():
        pin_rel = _LEGACY_PLAYWRIGHT_PIN_FILE
    pin_data = _loads_strict_json(_regular_file(root_path, pin_rel).read_text(encoding="utf-8"))
    image = pin_data.get("image") if isinstance(pin_data, dict) else None
    if not isinstance(image, str) or not image:
        raise ValueError(f"{pin_rel}: missing pinned image")
    match = _PLAYWRIGHT_PIN_RE.fullmatch(image)
    if match is None:
        raise ValueError(
            f'{pin_rel}: "{image}" is not {PLAYWRIGHT_UPSTREAM}:v<version>-noble@sha256:<digest>'
        )
    pin_version, digest = match.group(1), match.group(2)
    if pin_version != locked_version:
        raise ValueError(
            f"{pin_rel}: pinned at v{pin_version}-noble, but package-lock.json locks @playwright/test {locked_version}"
        )
    return {
        "image": image,
        "version": locked_version,
        "digest": digest,
        "short_sha": digest.removeprefix("sha256:")[:12],
    }


def playwright_mirror_refs(pinned: dict[str, str], cache_image: str) -> dict[str, str]:
    """Return the GHCR mirror tag, tagged+digest ref, and digest-only ref for a pinned Playwright image."""
    repo = validate_cache_image(cache_image)
    digest = pinned["digest"]
    short_sha = pinned["short_sha"]
    if _DIGEST_RE.fullmatch(digest) is None:
        raise ValueError(f"invalid digest: {digest!r}")
    tag = f"{repo}:playwright-{short_sha}"
    return {
        "tag": tag,
        "ref": f"{tag}@{digest}",
        "digest_ref": f"{repo}@{digest}",
    }


def _write_github_output(github_output: str | os.PathLike[str] | None, pairs: dict[str, str]) -> None:
    if not github_output:
        return
    with open(github_output, "a", encoding="utf-8") as fh:
        for key, value in pairs.items():
            fh.write(f"{key}={value}\n")


def pull_dev_image(
    root: str | os.PathLike[str],
    *,
    cache_image: str,
    target_tag: str = DEFAULT_DEV_TARGET_TAG,
    platform: str = DEFAULT_DEV_PLATFORM,
    github_output: str | os.PathLike[str] | None = None,
    runner: CommandRunner = _default_runner,
) -> dict[str, Any]:
    """Pull the content-addressed prebuilt `frankenphp_dev` image and tag it for Compose, or report a miss."""
    repo = validate_cache_image(cache_image)
    if _TARGET_TAG_RE.fullmatch(target_tag) is None:
        raise ValueError(f"invalid target tag: {target_tag!r}")
    if platform and _PLATFORM_RE.fullmatch(platform) is None:
        raise ValueError(f"invalid platform: {platform!r}")

    tag = dev_image_tag(root)
    ref = f"{repo}:{tag}"
    pull_cmd = ["docker", "pull", *(["--platform", platform] if platform else []), ref]
    pulled = runner(pull_cmd)
    hit = False
    if pulled.returncode == 0:
        arch_ok = True
        if platform:
            inspected = runner(["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", ref])
            actual_platform = inspected.stdout.strip()
            if inspected.returncode != 0 or actual_platform != platform:
                arch_ok = False
                print(
                    f"Prebuilt test host image {ref} platform mismatch "
                    f"(expected {platform}, got {actual_platform or 'unknown'}); falling back to local build",
                    file=sys.stderr,
                )
        if arch_ok:
            tagged = runner(["docker", "tag", ref, target_tag])
            if tagged.returncode == 0:
                hit = True
                print(f"Pulled prebuilt test host image {ref} -> {target_tag}")
            else:
                detail = (tagged.stderr or tagged.stdout).strip()
                print(f"Failed to tag prebuilt test host image {ref}: {detail}", file=sys.stderr)
    else:
        print(f"Prebuilt test host image {ref} not available; falling back to local build")

    _write_github_output(github_output, {"hit": "true" if hit else "false", "tag": tag, "ref": ref})
    return {"hit": hit, "tag": tag, "ref": ref}


def mirror_playwright_image(
    root: str | os.PathLike[str],
    *,
    cache_image: str,
    runner: CommandRunner = _default_runner,
) -> str:
    """Mirror the digest-pinned Playwright image to GHCR and verify the mirrored manifest digest matches."""
    pinned = read_pinned_playwright(root)
    refs = playwright_mirror_refs(pinned, cache_image)
    mirror_tag = refs["tag"]
    expected_digest = pinned["digest"]

    existing = runner(["docker", "buildx", "imagetools", "inspect", mirror_tag, "--format", "{{.Manifest.Digest}}"])
    if existing.returncode == 0 and existing.stdout.strip() == expected_digest:
        print(f"Playwright mirror already current: {refs['ref']}")
        return refs["ref"]

    copied = runner(["docker", "buildx", "imagetools", "create", "--prefer-index=false", "--tag", mirror_tag, pinned["image"]])
    if copied.returncode != 0:
        detail = (copied.stderr or copied.stdout).strip()
        raise RuntimeError(f"Failed to mirror {pinned['image']} to {mirror_tag}: {detail}")

    verified = runner(["docker", "buildx", "imagetools", "inspect", mirror_tag, "--format", "{{.Manifest.Digest}}"])
    actual_digest = verified.stdout.strip()
    if verified.returncode != 0 or actual_digest != expected_digest:
        raise RuntimeError(
            f"Playwright mirror digest mismatch for {mirror_tag}: expected {expected_digest}, got {actual_digest or 'none'}"
        )
    print(f"Mirrored Playwright image: {refs['ref']}")
    return refs["ref"]


def pull_playwright_image(
    root: str | os.PathLike[str],
    *,
    cache_image: str | None = None,
    retries: int = 2,
    retry_delay: float = 10.0,
    runner: CommandRunner = _default_runner,
    sleeper: Sleeper = time.sleep,
) -> str:
    """Pull the digest-pinned Playwright image from GHCR mirror first, falling back to pinned MCR with retries."""
    if retries < 1:
        raise ValueError(f"retries must be >= 1, got {retries}")
    pinned = read_pinned_playwright(root)
    if cache_image:
        mirror_ref = playwright_mirror_refs(pinned, cache_image)["ref"]
        mirrored = runner(["docker", "pull", mirror_ref])
        if mirrored.returncode == 0:
            print(f"Pulled Playwright image from GHCR mirror: {mirror_ref}")
            return mirror_ref
        print(f"GHCR Playwright mirror miss ({mirror_ref}); falling back to pinned upstream {pinned['image']}")

    upstream = pinned["image"]
    last_error = ""
    for attempt in range(1, retries + 1):
        pulled = runner(["docker", "pull", upstream])
        if pulled.returncode == 0:
            print(f"Pulled pinned Playwright image: {upstream}")
            return upstream
        last_error = (pulled.stderr or pulled.stdout).strip()
        if attempt < retries:
            print(f"::warning::docker pull {upstream} failed (attempt {attempt} of {retries}); retrying in {retry_delay:g}s")
            sleeper(retry_delay)
    raise RuntimeError(f"Failed to pull pinned Playwright image {upstream} after {retries} attempts: {last_error}")


def resolve_playwright_image(
    root: str | os.PathLike[str],
    *,
    cache_image: str | None = None,
    runner: CommandRunner = _default_runner,
) -> str:
    """Return the local digest-pinned Playwright mirror ref if pulled, otherwise the digest-pinned upstream ref."""
    pinned = read_pinned_playwright(root)
    if cache_image:
        refs = playwright_mirror_refs(pinned, cache_image)
        for candidate in (refs["ref"], refs["digest_ref"]):
            if runner(["docker", "image", "inspect", candidate]).returncode == 0:
                return candidate
    return pinned["image"]


def _parse_args(argv: list[str]) -> tuple[str, dict[str, str]]:
    if not argv:
        raise ValueError("missing command")
    command = argv[0]
    rest = argv[1:]
    opts: dict[str, str] = {}
    if len(rest) % 2 != 0:
        raise ValueError("options must be --key value pairs")
    for idx in range(0, len(rest), 2):
        key = rest[idx]
        if not key.startswith("--") or len(key) <= 2:
            raise ValueError(f"bad option: {key}")
        opts[key[2:]] = rest[idx + 1]
    return command, opts


def main(argv: list[str]) -> int:
    try:
        command, opts = _parse_args(argv)
    except ValueError as error:
        print(f"image-cache: {error}", file=sys.stderr)
        return 64

    root = Path(opts.get("root", "."))
    try:
        if command == "dev-tag":
            print(dev_image_tag(root))
            return 0
        if command == "pull-dev":
            cache_image = resolve_cache_image(cache_image=opts.get("cache-image"), repo=opts.get("repo"))
            if not cache_image:
                raise ValueError("pull-dev requires --cache-image or --repo")
            pull_dev_image(
                root,
                cache_image=cache_image,
                target_tag=opts.get("target-tag", DEFAULT_DEV_TARGET_TAG),
                platform=opts.get("platform", DEFAULT_DEV_PLATFORM),
                github_output=opts.get("github-output"),
            )
            return 0
        if command == "mirror-playwright":
            cache_image = resolve_cache_image(cache_image=opts.get("cache-image"), repo=opts.get("repo"))
            if not cache_image:
                raise ValueError("mirror-playwright requires --cache-image or --repo")
            mirror_playwright_image(root, cache_image=cache_image)
            return 0
        if command == "pull-playwright":
            cache_image = resolve_cache_image(cache_image=opts.get("cache-image"), repo=opts.get("repo"))
            retries = int(opts.get("retries", "2"))
            retry_delay = float(opts.get("retry-delay", "10"))
            pull_playwright_image(root, cache_image=cache_image, retries=retries, retry_delay=retry_delay)
            return 0
        if command == "resolve-playwright":
            cache_image = resolve_cache_image(cache_image=opts.get("cache-image"), repo=opts.get("repo"))
            print(resolve_playwright_image(root, cache_image=cache_image))
            return 0
        print(f"image-cache: unknown command {command}", file=sys.stderr)
        return 64
    except Exception as error:  # noqa: BLE001
        print(f"::error::image-cache: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
