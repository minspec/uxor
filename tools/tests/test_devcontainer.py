"""Security invariants for the optional contributor devcontainer (.devcontainer/devcontainer.json).

Run: python3 -I -S -B -m unittest tools/tests/test_devcontainer.py
"""

import re
from typing import Any
import unittest

from tools.lib.kit import REPO_ROOT, loads_strict_json, read_utf8

_DIGEST_PINNED_IMAGE_RE = re.compile(r"^[^@\s]+@sha256:[0-9a-f]{64}\Z", re.ASCII)

_LIFECYCLE_HOOK_KEYS: tuple[str, ...] = (
    "initializeCommand",
    "onCreateCommand",
    "updateContentCommand",
    "postCreateCommand",
    "postStartCommand",
    "postAttachCommand",
)

_FORBIDDEN_DOCKER_OR_PRIVILEGED_TOKENS: tuple[str, ...] = (
    "docker-outside-of-docker",
    "docker-in-docker",
    "docker.sock",
    "--privileged",
    "--pid=host",
    "--net=host",
    "--network=host",
)


def strip_jsonc_comments(source: str) -> str:
    """Remove // and /* ... */ JSONC comments while preserving string literals."""
    out: list[str] = []
    i = 0
    length = len(source)
    in_string = False

    while i < length:
        ch = source[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < length:
                out.append(source[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < length and source[i + 1] == "/":
            i += 2
            while i < length and source[i] != "\n":
                i += 1
            continue

        if ch == "/" and i + 1 < length and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            if end == -1:
                raise ValueError("Unterminated /* comment in JSONC.")
            # Preserve newlines for accurate parse error line numbers.
            out.append("\n" * source[i : end + 2].count("\n"))
            i = end + 2
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def devcontainer_problems(config: dict[str, Any]) -> list[str]:
    """Validate immutable image pinning, zero lifecycle command hooks, and zero Docker-socket/privileged escape hatches."""
    problems: list[str] = []

    image = config.get("image")
    if not isinstance(image, str) or _DIGEST_PINNED_IMAGE_RE.match(image) is None:
        problems.append("devcontainer.json: 'image' must be pinned to an immutable @sha256:<64-hex> digest")

    for alt_key in ("build", "dockerFile", "dockerComposeFile"):
        if alt_key in config:
            problems.append(f"devcontainer.json: '{alt_key}' is not allowed; use a digest-pinned 'image'")

    for hook in _LIFECYCLE_HOOK_KEYS:
        if hook in config:
            problems.append(f"devcontainer.json: lifecycle hook '{hook}' must not execute checkout code automatically")

    features = config.get("features")
    if features:
        problems.append("devcontainer.json: 'features' must be omitted or empty (no unpinned or privileged features)")
        if isinstance(features, dict):
            for feature_ref in features:
                lower_ref = str(feature_ref).lower()
                for token in _FORBIDDEN_DOCKER_OR_PRIVILEGED_TOKENS:
                    if token in lower_ref:
                        problems.append(f"devcontainer.json: forbidden feature '{feature_ref}' ({token})")

    if config.get("privileged"):
        problems.append("devcontainer.json: 'privileged' must not be enabled")

    for priv_key in ("capAdd", "securityOpt"):
        if config.get(priv_key):
            problems.append(f"devcontainer.json: '{priv_key}' must not grant extra container capabilities")

    for list_key in ("mounts", "runArgs"):
        entries = config.get(list_key)
        if isinstance(entries, list):
            for entry in entries:
                lower_entry = str(entry).lower()
                for token in _FORBIDDEN_DOCKER_OR_PRIVILEGED_TOKENS:
                    if token in lower_entry:
                        problems.append(f"devcontainer.json: '{list_key}' must not contain '{token}'")

    remote_user = config.get("remoteUser")
    if not isinstance(remote_user, str) or not remote_user.strip() or remote_user.strip().lower() in ("root", "0"):
        problems.append("devcontainer.json: 'remoteUser' must be a non-root user")

    return problems


class DevcontainerSecurityTest(unittest.TestCase):
    def _load_repo_devcontainer(self) -> dict[str, Any]:
        path = REPO_ROOT / ".devcontainer" / "devcontainer.json"
        self.assertTrue(path.is_file() and not path.is_symlink(), f"{path} must be a regular non-symlink file")
        parsed = loads_strict_json(strip_jsonc_comments(read_utf8(path)))
        self.assertIsInstance(parsed, dict)
        return parsed

    def test_repo_devcontainer_satisfies_security_invariants(self) -> None:
        config = self._load_repo_devcontainer()
        self.assertEqual(devcontainer_problems(config), [])

    def test_rejects_unpinned_image_lifecycle_hooks_and_docker_socket_or_privileged_settings(self) -> None:
        base = self._load_repo_devcontainer()

        mutations: tuple[tuple[str, dict[str, Any], str], ...] = (
            (
                "unpinned-tag-image",
                {**base, "image": "mcr.microsoft.com/devcontainers/php:1-8.4-bookworm"},
                "@sha256:",
            ),
            (
                "short-digest",
                {**base, "image": "mcr.microsoft.com/devcontainers/php:1-8.4-bookworm@sha256:deadbeef"},
                "@sha256:",
            ),
            (
                "dockerfile-escape-hatch",
                {**base, "build": {"dockerfile": "Dockerfile"}},
                "'build' is not allowed",
            ),
            (
                "post-create-command",
                {**base, "postCreateCommand": "./tools/check --fast"},
                "lifecycle hook 'postCreateCommand'",
            ),
            (
                "on-create-command",
                {**base, "onCreateCommand": "echo hi"},
                "lifecycle hook 'onCreateCommand'",
            ),
            (
                "initialize-command",
                {**base, "initializeCommand": "echo hi"},
                "lifecycle hook 'initializeCommand'",
            ),
            (
                "update-content-command",
                {**base, "updateContentCommand": "echo hi"},
                "lifecycle hook 'updateContentCommand'",
            ),
            (
                "post-start-command",
                {**base, "postStartCommand": "echo hi"},
                "lifecycle hook 'postStartCommand'",
            ),
            (
                "post-attach-command",
                {**base, "postAttachCommand": "echo hi"},
                "lifecycle hook 'postAttachCommand'",
            ),
            (
                "docker-outside-of-docker-feature",
                {**base, "features": {"ghcr.io/devcontainers/features/docker-outside-of-docker:1": {}}},
                "docker-outside-of-docker",
            ),
            (
                "unpinned-node-feature",
                {**base, "features": {"ghcr.io/devcontainers/features/node:1": {"version": "26"}}},
                "'features' must be omitted or empty",
            ),
            (
                "docker-sock-mount",
                {**base, "mounts": ["source=/var/run/docker.sock,target=/var/run/docker.sock,type=bind"]},
                "docker.sock",
            ),
            (
                "privileged-run-arg",
                {**base, "runArgs": ["--privileged"]},
                "--privileged",
            ),
            (
                "privileged-flag",
                {**base, "privileged": True},
                "'privileged' must not be enabled",
            ),
            (
                "cap-add",
                {**base, "capAdd": ["SYS_PTRACE"]},
                "'capAdd'",
            ),
            (
                "root-remote-user",
                {**base, "remoteUser": "root"},
                "non-root user",
            ),
        )

        for label, mutated, expected in mutations:
            with self.subTest(case=label):
                found = "\n".join(devcontainer_problems(mutated))
                self.assertIn(expected, found)

    def test_strip_jsonc_comments_preserves_urls_in_strings(self) -> None:
        raw = '// header\n{"url": "https://example.com//path", /* block */ "ok": true}\n'
        parsed = loads_strict_json(strip_jsonc_comments(raw))
        self.assertEqual(parsed, {"url": "https://example.com//path", "ok": True})


if __name__ == "__main__":
    unittest.main()
