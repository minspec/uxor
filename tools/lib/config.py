"""Shared repository configuration paths and strict loaders for ``config/``."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

from tools.lib.kit import REPO_ROOT, load_strict_json

PROJECT_CONFIG_REL = "config/project/project.json"
COMPANIONS_CONFIG_REL = "config/project/companions.json"
ONTOLOGY_CONFIG_REL = "config/project/ontology.json"
PLAYWRIGHT_IMAGE_CONFIG_REL = "config/ci/playwright-image.json"
SHARD_TIMINGS_CONFIG_REL = "config/ci/shard-timings.json"
SECURITY_SINKS_CONFIG_REL = "config/security/sinks.json"
LAB_PAGES_CONFIG_REL = "config/tests/lab-pages.json"
PERF_BASELINE_CONFIG_REL = "config/tests/perf-baseline.json"
PLANTED_FAULTS_CONFIG_REL = "config/tests/planted-faults.json"
AGENT_SETUP_CONFIG_REL = "config/tools/agent-setup.json"
PHPSTAN_CONFIG_REL = "config/tools/phpstan.neon"

_HEX_SHA40_RE = re.compile(r"^[0-9a-f]{40}\Z")
_HTTPS_URL_RE = re.compile(r"^https://[^\s]+\Z")
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")


def config_path(rel_path: str, root: str | os.PathLike[str] = REPO_ROOT) -> Path:
    """Return the absolute path to a repository config file under ``root``."""
    return Path(root) / rel_path


def _require_non_empty_str(mapping: dict[str, Any], key: str, context: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context}: missing non-empty string {key!r}")
    return value.strip()


def _require_https_url(mapping: dict[str, Any], key: str, context: str) -> str:
    value = _require_non_empty_str(mapping, key, context)
    if not _HTTPS_URL_RE.match(value):
        raise ValueError(f"{context}: {key!r} must be an https:// URL, got {value!r}")
    return value


def load_project_config(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and validate ``config/project/project.json``."""
    path = config_path(PROJECT_CONFIG_REL, root)
    raw = load_strict_json(path)
    if not isinstance(raw, dict):
        raise ValueError(f"{PROJECT_CONFIG_REL} must contain a JSON object.")
    if raw.get("version") != 1:
        raise ValueError(f"{PROJECT_CONFIG_REL}: version must be 1.")

    org = _require_non_empty_str(raw, "org", PROJECT_CONFIG_REL)
    repo = _require_non_empty_str(raw, "repo", PROJECT_CONFIG_REL)
    if not _REPO_SLUG_RE.match(repo):
        raise ValueError(f"{PROJECT_CONFIG_REL}: invalid repo slug {repo!r}")
    docs_url = _require_https_url(raw, "docsUrl", PROJECT_CONFIG_REL)
    if not docs_url.endswith("/"):
        docs_url = f"{docs_url}/"

    branches = raw.get("branches")
    if not isinstance(branches, dict):
        raise ValueError(f"{PROJECT_CONFIG_REL}: 'branches' must be an object.")
    default_branch = _require_non_empty_str(branches, "default", f"{PROJECT_CONFIG_REL}.branches")
    dev_branch = _require_non_empty_str(branches, "development", f"{PROJECT_CONFIG_REL}.branches")

    raw_repos = raw.get("repos")
    if not isinstance(raw_repos, dict) or not raw_repos:
        raise ValueError(f"{PROJECT_CONFIG_REL}: 'repos' must be a non-empty object.")
    repos: dict[str, dict[str, str]] = {}
    for key, entry in raw_repos.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(entry, dict):
            raise ValueError(f"{PROJECT_CONFIG_REL}.repos: invalid entry {key!r}")
        ctx = f"{PROJECT_CONFIG_REL}.repos.{key}"
        entry_repo = _require_non_empty_str(entry, "repo", ctx)
        if not _REPO_SLUG_RE.match(entry_repo):
            raise ValueError(f"{ctx}: invalid repo slug {entry_repo!r}")
        entry_docs = _require_https_url(entry, "docsUrl", ctx)
        if not entry_docs.endswith("/"):
            entry_docs = f"{entry_docs}/"
        normalized: dict[str, str] = {"repo": entry_repo, "docsUrl": entry_docs}
        if "packageName" in entry:
            normalized["packageName"] = _require_non_empty_str(entry, "packageName", ctx)
        repos[key] = normalized

    raw_ports = raw.get("ports")
    if not isinstance(raw_ports, dict):
        raise ValueError(f"{PROJECT_CONFIG_REL}: 'ports' must be an object.")
    ports: dict[str, int] = {}
    for port_key in ("testHost", "website"):
        port_val = raw_ports.get(port_key)
        if not isinstance(port_val, int) or isinstance(port_val, bool) or not (1 <= port_val <= 65535):
            raise ValueError(f"{PROJECT_CONFIG_REL}.ports.{port_key} must be an integer TCP port (1-65535).")
        ports[port_key] = port_val

    return {
        "version": 1,
        "org": org,
        "repo": repo,
        "branches": {"default": default_branch, "development": dev_branch},
        "docsUrl": docs_url,
        "repos": repos,
        "ports": ports,
    }


def load_agent_setup_config(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and validate ``config/tools/agent-setup.json``."""
    path = config_path(AGENT_SETUP_CONFIG_REL, root)
    raw = load_strict_json(path)
    if not isinstance(raw, dict):
        raise ValueError(f"{AGENT_SETUP_CONFIG_REL} must contain a JSON object.")
    if raw.get("version") != 1:
        raise ValueError(f"{AGENT_SETUP_CONFIG_REL}: version must be 1.")

    serena = raw.get("serena")
    if not isinstance(serena, dict):
        raise ValueError(f"{AGENT_SETUP_CONFIG_REL}: 'serena' must be an object.")
    s_ctx = f"{AGENT_SETUP_CONFIG_REL}.serena"
    serena_server_name = _require_non_empty_str(serena, "serverName", s_ctx)
    serena_repo_url = _require_https_url(serena, "repoUrl", s_ctx)
    serena_commit_sha = _require_non_empty_str(serena, "commitSha", s_ctx).lower()
    if not _HEX_SHA40_RE.match(serena_commit_sha):
        raise ValueError(f"{s_ctx}: commitSha must be a 40-character lowercase hex SHA.")
    raw_backends = serena.get("supportedPhpBackends")
    if (
        not isinstance(raw_backends, list)
        or not raw_backends
        or not all(isinstance(b, str) and b.strip() for b in raw_backends)
    ):
        raise ValueError(f"{s_ctx}: supportedPhpBackends must be a non-empty list of strings.")
    supported_backends = tuple(b.strip() for b in raw_backends)
    default_backend = _require_non_empty_str(serena, "defaultPhpBackend", s_ctx)
    if default_backend not in supported_backends:
        raise ValueError(f"{s_ctx}: defaultPhpBackend {default_backend!r} must be in supportedPhpBackends.")
    project_config_path = _require_non_empty_str(serena, "projectConfigPath", s_ctx)

    mate = raw.get("mate")
    if not isinstance(mate, dict):
        raise ValueError(f"{AGENT_SETUP_CONFIG_REL}: 'mate' must be an object.")
    m_ctx = f"{AGENT_SETUP_CONFIG_REL}.mate"
    mate_server_name = _require_non_empty_str(mate, "serverName", m_ctx)
    wrapper_git_path = _require_non_empty_str(mate, "wrapperGitPath", m_ctx)
    raw_pinned = mate.get("pinnedFiles")
    if (
        not isinstance(raw_pinned, list)
        or not raw_pinned
        or not all(isinstance(item, str) and item.strip() for item in raw_pinned)
    ):
        raise ValueError(f"{m_ctx}: pinnedFiles must be a non-empty list of relative file paths.")
    pinned_files = tuple(item.strip() for item in raw_pinned)

    return {
        "version": 1,
        "serena": {
            "serverName": serena_server_name,
            "repoUrl": serena_repo_url,
            "commitSha": serena_commit_sha,
            "defaultPhpBackend": default_backend,
            "supportedPhpBackends": supported_backends,
            "projectConfigPath": project_config_path,
        },
        "mate": {
            "serverName": mate_server_name,
            "wrapperGitPath": wrapper_git_path,
            "pinnedFiles": pinned_files,
        },
    }


def validate_project_config_consistency(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Cross-check ``config/project/project.json`` against manifest, companions, and ontology."""
    root_path = Path(root)
    problems: list[str] = []
    project = load_project_config(root_path)
    repos = project["repos"]

    # 1. Cross-check against root manifest.json homepage.
    manifest = load_strict_json(root_path / "manifest.json")
    expected_homepage = f"https://github.com/{project['repo']}"
    if isinstance(manifest, dict) and manifest.get("homepage") != expected_homepage:
        problems.append(
            f"{PROJECT_CONFIG_REL}: repo {project['repo']!r} implies homepage {expected_homepage!r}, "
            f"but manifest.json has {manifest.get('homepage')!r}"
        )
    uxor_entry = repos.get("uxor")
    if uxor_entry is None:
        problems.append(f"{PROJECT_CONFIG_REL}: repos must include 'uxor'")
    else:
        if uxor_entry["repo"] != project["repo"]:
            problems.append(f"{PROJECT_CONFIG_REL}: repos.uxor.repo must match top-level repo")
        if uxor_entry["docsUrl"] != project["docsUrl"]:
            problems.append(f"{PROJECT_CONFIG_REL}: repos.uxor.docsUrl must match top-level docsUrl")

    # 2. Cross-check against config/project/companions.json.
    companions = load_strict_json(root_path / COMPANIONS_CONFIG_REL)
    if isinstance(companions, list):
        by_repo = {entry["repo"]: entry for entry in repos.values()}
        for item in companions:
            if not isinstance(item, dict):
                continue
            repo_slug = item.get("repo")
            if not isinstance(repo_slug, str):
                continue
            matched = by_repo.get(repo_slug)
            if matched is None:
                problems.append(f"{PROJECT_CONFIG_REL}: missing repos entry for companion {repo_slug!r}")
                continue
            item_docs = str(item.get("docsUrl", "")).rstrip("/") + "/"
            if matched["docsUrl"] != item_docs:
                problems.append(
                    f"{PROJECT_CONFIG_REL}: docsUrl for {repo_slug!r} ({matched['docsUrl']!r}) "
                    f"differs from {COMPANIONS_CONFIG_REL} ({item_docs!r})"
                )
            if matched.get("packageName") != item.get("packageName"):
                problems.append(
                    f"{PROJECT_CONFIG_REL}: packageName for {repo_slug!r} ({matched.get('packageName')!r}) "
                    f"differs from {COMPANIONS_CONFIG_REL} ({item.get('packageName')!r})"
                )

    # 3. Cross-check external docsUrl locations in config/project/ontology.json.
    ontology = load_strict_json(root_path / ONTOLOGY_CONFIG_REL)
    if isinstance(ontology, dict):
        term_locations = {
            term["id"]: term.get("location")
            for term in ontology.get("terms", [])
            if isinstance(term, dict) and isinstance(term.get("id"), str)
        }
        ontology_repo_map = {
            "demo-app": "uxor-demo-app",
            "uxor-companion": "uxor-companion",
            "symple": "symple",
        }
        for term_id, repo_key in ontology_repo_map.items():
            repo_entry = repos.get(repo_key)
            if repo_entry is None:
                problems.append(f"{PROJECT_CONFIG_REL}: missing repos entry {repo_key!r}")
                continue
            loc = term_locations.get(term_id)
            if loc != repo_entry["docsUrl"]:
                problems.append(
                    f"{PROJECT_CONFIG_REL}: repos.{repo_key}.docsUrl ({repo_entry['docsUrl']!r}) "
                    f"differs from {ONTOLOGY_CONFIG_REL} term {term_id!r} location ({loc!r})"
                )

    return problems
