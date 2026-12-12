#!/usr/bin/env python3
"""Discover, validate, apply and propose Playwright image digest pin refreshes."""

from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any

BROWSER_IMAGE = "mcr.microsoft.com/playwright"
ROOT_BROWSER_PIN = "config/ci/playwright-image.json"
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$", re.ASCII)
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$", re.ASCII)
_PATCH_VERSION_RE = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)$", re.ASCII)
_UPSTREAM_RE = re.compile(
    r"^(?:[a-z0-9]+(?:[._-][a-z0-9]+)*(?::[0-9]+)?/)*"
    r"[a-z0-9]+(?:[._-][a-z0-9]+)*:[0-9A-Za-z_][0-9A-Za-z_.-]{0,127}$",
    re.ASCII,
)
_REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$", re.ASCII)
_SLUG_RE = re.compile(r"^[\w-]+$", re.ASCII)


def _command(
    program: str,
    args: list[str],
    *,
    cwd: str | None = None,
    input_text: str | None = None,
) -> str:
    proc = subprocess.run(
        [program, *args],
        cwd=cwd,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return proc.stdout.strip()


def _regular_file(root: str, rel_path: str) -> str:
    file_path = os.path.join(root, rel_path)
    try:
        real = os.path.realpath(file_path)
        info = os.lstat(file_path)
    except OSError as error:
        raise ValueError(f"Expected a regular file in the candidate checkout: {rel_path}") from error
    if not real.startswith(root + os.sep) or not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise ValueError(f"Expected a regular file in the candidate checkout: {rel_path}")
    return file_path


def _read(root: str, rel_path: str) -> str:
    with open(_regular_file(root, rel_path), "r", encoding="utf-8") as fh:
        return fh.read()


def _owned_files() -> set[str]:
    return {ROOT_BROWSER_PIN}


def _platform_key(descriptor: dict[str, Any]) -> str | None:
    os_name = descriptor.get("os")
    architecture = descriptor.get("architecture")
    variant = descriptor.get("variant")
    if not (os_name and architecture) or os_name == "unknown" or architecture == "unknown":
        return None
    return "/".join(part for part in (os_name, architecture, variant) if part)


def inspect_registry(reference: str) -> dict[str, Any]:
    args = ["buildx", "imagetools", "inspect", reference, "--format"]
    metadata = json.loads(_command("docker", [*args, "{{json .Manifest}}"]))
    digest = metadata.get("digest") if isinstance(metadata, dict) else None
    if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
        raise ValueError(f"No registry digest: {reference}")
    manifests = metadata.get("manifests")
    if isinstance(manifests, list):
        platforms = [
            _platform_key(entry.get("platform") or {})
            for entry in manifests
            if (entry.get("annotations") or {}).get("vnd.docker.reference.type") != "attestation-manifest"
        ]
    else:
        image_info = json.loads(_command("docker", [*args, "{{json .Image}}"]))
        platforms = [_platform_key(image_info if isinstance(image_info, dict) else {})]
    return {"digest": digest, "platforms": {p for p in platforms if p}}


def refresher(inspect: Callable[[str], dict[str, Any]] = inspect_registry) -> Callable[[str, str, str | None], str]:
    seen: dict[str, dict[str, Any]] = {}

    def get(reference: str) -> dict[str, Any]:
        if reference not in seen:
            seen[reference] = inspect(reference)
        return seen[reference]

    def refresh(tag: str, digest: str, next_tag: str | None = None) -> str:
        target_tag = tag if next_tag is None else next_tag
        if (
            not isinstance(tag, str)
            or not isinstance(target_tag, str)
            or not isinstance(digest, str)
            or not _UPSTREAM_RE.fullmatch(tag)
            or not _UPSTREAM_RE.fullmatch(target_tag)
            or not _DIGEST_RE.fullmatch(digest)
        ):
            raise ValueError(f"Unsupported image pin: {tag}")
        next_info = get(target_tag)
        next_digest = next_info.get("digest") if isinstance(next_info, dict) else None
        if not isinstance(next_digest, str) or not _DIGEST_RE.fullmatch(next_digest):
            raise ValueError(f"Invalid registry digest: {target_tag}")
        if next_digest == digest and tag == target_tag:
            return f"{tag}@{digest}"
        prior = get(f"{tag}@{digest}")
        prior_platforms = prior.get("platforms") or set()
        next_platforms = next_info.get("platforms") or set()
        if (
            prior.get("digest") != digest
            or not prior_platforms
            or "linux/amd64" not in next_platforms
            or any(platform not in next_platforms for platform in prior_platforms)
        ):
            raise ValueError(f"Registry update loses an existing or required platform: {tag} → {target_tag}")
        return f"{target_tag}@{next_digest}"

    return refresh


def _locked_version(lock: dict[str, Any], name: str) -> str | None:
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        return None
    entry = packages.get(f"node_modules/{name}")
    return entry.get("version") if isinstance(entry, dict) else None


def _browser_pin(version: str) -> str:
    return f"{BROWSER_IMAGE}:v{version}-noble"


def _validate_browser_group(root: str, updates: dict[str, str] | None = None) -> None:
    override = updates or {}

    def load(rel_path: str) -> str:
        return override[rel_path] if rel_path in override else _read(root, rel_path)

    previous_root = json.loads(_read(root, "package-lock.json"))
    root_version = _locked_version(previous_root, "@playwright/test")
    pin_data = json.loads(load(ROOT_BROWSER_PIN))
    root_pin = pin_data.get("image") if isinstance(pin_data, dict) else None
    parts = root_pin.split("@") if isinstance(root_pin, str) else []
    root_tag = parts[0] if len(parts) >= 1 else ""
    root_digest = parts[1] if len(parts) >= 2 else ""
    if (
        not isinstance(pin_data, dict)
        or len(pin_data) != 1
        or not isinstance(root_version, str)
        or not _PATCH_VERSION_RE.fullmatch(root_version)
        or root_tag != _browser_pin(root_version)
        or not _DIGEST_RE.fullmatch(root_digest)
        or root_pin != f"{root_tag}@{root_digest}"
    ):
        raise ValueError("Root Playwright image does not match its locked browser client")


def _apply_browser_updates(
    root: str,
    changes: dict[str, str],
    refresh: Callable[[str, str], str],
) -> None:
    _validate_browser_group(root)
    # The screenshot suite has its own browser version. Its lock and baselines move in an explicit review.
    tag, digest = json.loads(_read(root, ROOT_BROWSER_PIN))["image"].split("@")
    changes[ROOT_BROWSER_PIN] = json.dumps({"image": refresh(tag, digest)}, indent=4, ensure_ascii=False) + "\n"
    _validate_browser_group(root, changes)


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_changes(root: str, updates: dict[str, str]) -> None:
    _validate_browser_group(root, updates)


def discover(root: str, *, inspect: Callable[[str], dict[str, Any]] = inspect_registry) -> dict[str, Any]:
    checked = os.path.realpath(root)
    refresh = refresher(inspect)
    changes: dict[str, str] = {}
    _apply_browser_updates(checked, changes, refresh)
    base = _command("git", ["rev-parse", "HEAD"], cwd=checked)
    files: list[dict[str, str]] = []
    for rel_path, after in changes.items():
        before = _read(checked, rel_path)
        if after != before:
            files.append({"path": rel_path, "before": _fingerprint(before), "after": after})
    return {"base": base, "files": files}


def apply(root: str, plan: dict[str, Any]) -> list[str]:
    checked = os.path.realpath(root)
    owned = _owned_files()
    base = plan.get("base") if isinstance(plan, dict) else None
    plan_files = plan.get("files") if isinstance(plan, dict) else None
    if (
        not isinstance(base, str)
        or not _COMMIT_RE.fullmatch(base)
        or _command("git", ["rev-parse", "HEAD"], cwd=checked) != base
        or not isinstance(plan_files, list)
        or len(plan_files) > len(owned)
    ):
        raise ValueError("The proposal must apply to the exact candidate commit")
    updates: dict[str, str] = {}
    for entry in plan_files:
        rel_path = entry.get("path") if isinstance(entry, dict) else None
        before = entry.get("before") if isinstance(entry, dict) else None
        after = entry.get("after") if isinstance(entry, dict) else None
        if (
            rel_path not in owned
            or rel_path in updates
            or not isinstance(after, str)
            or len(after) > 1024 * 1024
            or _fingerprint(_read(checked, rel_path)) != before
            or _fingerprint(after) == before
        ):
            raise ValueError(f"Invalid or stale image pin update: {rel_path}")
        updates[rel_path] = after
    _validate_changes(checked, updates)
    for rel_path, content in updates.items():
        with open(_regular_file(checked, rel_path), "w", encoding="utf-8") as fh:
            fh.write(content)
    return list(updates.keys())


def _api(*args: str) -> Any:
    return json.loads(_command("gh", ["api", *args]))


def _send(method: str, path: str, payload: dict[str, Any]) -> Any:
    return json.loads(
        _command(
            "gh",
            ["api", "-X", method, path, "--input", "-"],
            input_text=json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
        )
    )


def propose(root: str, plan: dict[str, Any], *, repository: str | None, app_slug: str | None) -> str:
    if (
        not isinstance(repository, str)
        or not isinstance(app_slug, str)
        or not _REPO_RE.fullmatch(repository)
        or not _SLUG_RE.fullmatch(app_slug)
    ):
        raise ValueError("A repository and the installation App identity are required")
    checked = os.path.realpath(root)
    owner = repository.split("/")[0]
    repo = f"repos/{repository}"
    update_branch = "maintenance/image-pins"
    target = "dev"
    expected = _api(f"{repo}/git/ref/heads/{target}")["object"]["sha"]
    if expected != (plan.get("base") if isinstance(plan, dict) else None):
        raise ValueError("Development moved during discovery; rerun against the new head")
    files = apply(checked, plan)
    if not files:
        return "Image dependencies are current"
    branches = _api(f"{repo}/git/matching-refs/heads/{update_branch}")
    old_ref = next((item for item in branches if item.get("ref") == f"refs/heads/{update_branch}"), None)
    old = old_ref["object"]["sha"] if old_ref else None
    member = f"{app_slug}[bot]"
    if old and (
        not isinstance(old, str)
        or not _COMMIT_RE.fullmatch(old)
        or (_api(f"{repo}/commits/{old}").get("author") or {}).get("login") != member
    ):
        raise ValueError("The image proposal branch has a non-automation head")
    prs = _api("-X", "GET", f"{repo}/pulls", "-f", f"head={owner}:{update_branch}", "-f", "state=all")
    existing = [pr for pr in prs if pr.get("state") == "open"]
    if len(existing) > 1 or any(
        pr["user"]["login"] != member or pr["base"]["ref"] != target or pr["head"]["sha"] != old
        for pr in existing
    ):
        raise ValueError("The image proposal branch has an unrelated open pull request")
    tree = _send(
        "POST",
        f"{repo}/git/trees",
        {
            "base_tree": _command("git", ["rev-parse", "HEAD^{tree}"], cwd=checked),
            "tree": [
                {"path": rel_path, "mode": "100644", "type": "blob", "content": _read(checked, rel_path)}
                for rel_path in files
            ],
        },
    )["sha"]
    if not isinstance(tree, str) or not _COMMIT_RE.fullmatch(tree):
        raise ValueError("GitHub returned an invalid image proposal tree")
    old_commit = _api(f"{repo}/git/commits/{old}") if old else None
    if old_commit and (old_commit.get("tree") or {}).get("sha") == tree:
        if existing:
            return existing[0]["html_url"]
        if any(
            pr["head"]["sha"] == old and pr.get("state") == "closed" and not pr.get("merged_at")
            for pr in prs
        ):
            return "The previous proposal for this tree was closed"
    else:
        if _api(f"{repo}/git/ref/heads/{target}")["object"]["sha"] != expected:
            raise ValueError("Development moved while preparing the image proposal")
        parents = [old, expected] if old and old != expected else [expected]
        commit = _send(
            "POST",
            f"{repo}/git/commits",
            {"message": "chore(ci): refresh image pins", "tree": tree, "parents": parents},
        )["sha"]
        if (
            not isinstance(commit, str)
            or not _COMMIT_RE.fullmatch(commit)
            or (_api(f"{repo}/commits/{commit}").get("author") or {}).get("login") != member
        ):
            raise ValueError("GitHub did not verify the new image proposal commit as authored by the App")
        if old:
            _send("PATCH", f"{repo}/git/refs/heads/{update_branch}", {"sha": commit, "force": False})
        else:
            _send("POST", f"{repo}/git/refs", {"ref": f"refs/heads/{update_branch}", "sha": commit})
        if existing:
            return existing[0]["html_url"]
    return _send(
        "POST",
        f"{repo}/pulls",
        {
            "base": target,
            "head": update_branch,
            "title": "chore(ci): refresh image pins",
            "body": "Refresh the Playwright image digest pin. Review the candidate CI results before merging.",
        },
    )["html_url"]


def _parse_cli(argv: list[str]) -> tuple[str, dict[str, str | None]]:
    action = argv[0] if argv else ""
    rest = argv[1:]
    values: dict[str, str | None] = {"root": ".", "out": None, "plan": None}
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in ("--root", "--out", "--plan") and i + 1 < len(rest):
            i += 1
            values[arg[2:]] = rest[i]
        else:
            raise ValueError(f"Unknown or incomplete option: {arg}")
        i += 1
    return action, values


def main(argv: list[str]) -> int:
    action, values = _parse_cli(argv)
    root = str(Path(values["root"] or ".").resolve())
    if action == "plan" and values["out"] and not values["plan"]:
        report = discover(root)
        with open(values["out"], "w", encoding="utf-8") as fh:
            fh.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        if report["files"]:
            print(f"Image refresh: {', '.join(item['path'] for item in report['files'])}")
        else:
            print("Image dependencies are current")
        return 0
    if values["plan"] and not values["out"] and action in ("apply", "propose"):
        with open(values["plan"], "r", encoding="utf-8") as fh:
            report = json.load(fh)
        if action == "apply":
            print("\n".join(apply(root, report)))
        else:
            print(
                propose(
                    root,
                    report,
                    repository=os.environ.get("GITHUB_REPOSITORY"),
                    app_slug=os.environ.get("IMAGE_REFRESH_APP_SLUG"),
                )
            )
        return 0
    raise ValueError("Use plan --root <checkout> --out <plan> or apply/propose --root <checkout> --plan <plan>")


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as error:  # noqa: BLE001
        print(f"image-refresh: {error}", file=sys.stderr)
        raise SystemExit(1)
