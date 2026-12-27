"""Shared repository configuration paths and strict loaders for ``config/``."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from typing import Any

from tools.lib.kit import REPO_ROOT, load_strict_json, read_utf8

INDEX_CONFIG_REL = "config/index.json"
PROJECT_CONFIG_REL = "config/project/project.json"
KIT_CONFIG_REL = "config/project/kit.json"
COMPANIONS_CONFIG_REL = "config/project/companions.json"
ONTOLOGY_CONFIG_REL = "config/project/ontology.json"
BROWSER_SCOPE_CONFIG_REL = "config/ci/browser-scope.json"
PLAYWRIGHT_IMAGE_CONFIG_REL = "config/ci/playwright-image.json"
SHARD_TIMINGS_CONFIG_REL = "config/ci/shard-timings.json"
SECURITY_SINKS_CONFIG_REL = "config/security/sinks.json"
CONTRAST_PAIRS_CONFIG_REL = "config/tests/contrast-pairs.json"
TEST_INVENTORY_CONFIG_REL = "config/tests/inventory.json"
LAB_PAGES_CONFIG_REL = "config/tests/lab-pages.json"
PERF_BASELINE_CONFIG_REL = "config/tests/perf-baseline.json"
PLANTED_FAULTS_CONFIG_REL = "config/tests/planted-faults.json"
AGENT_SETUP_CONFIG_REL = "config/tools/agent-setup.json"
KIT_CONTEXT_SCHEMA_REL = "config/tools/kit-context-v1.schema.json"
KIT_CONTEXT_INDEX_SCHEMA_REL = "config/tools/kit-context-index-v3.schema.json"
PHPSTAN_CONFIG_REL = "config/tools/phpstan.neon"
WEBSITE_SITE_CONFIG_REL = "config/website/site.json"

ALL_CONFIG_RELS: tuple[str, ...] = (
    PROJECT_CONFIG_REL,
    KIT_CONFIG_REL,
    COMPANIONS_CONFIG_REL,
    ONTOLOGY_CONFIG_REL,
    BROWSER_SCOPE_CONFIG_REL,
    PLAYWRIGHT_IMAGE_CONFIG_REL,
    SHARD_TIMINGS_CONFIG_REL,
    SECURITY_SINKS_CONFIG_REL,
    CONTRAST_PAIRS_CONFIG_REL,
    TEST_INVENTORY_CONFIG_REL,
    LAB_PAGES_CONFIG_REL,
    PERF_BASELINE_CONFIG_REL,
    PLANTED_FAULTS_CONFIG_REL,
    AGENT_SETUP_CONFIG_REL,
    KIT_CONTEXT_SCHEMA_REL,
    KIT_CONTEXT_INDEX_SCHEMA_REL,
    PHPSTAN_CONFIG_REL,
    WEBSITE_SITE_CONFIG_REL,
)

_HEX_SHA40_RE = re.compile(r"^[0-9a-f]{40}\Z")
_HTTPS_URL_RE = re.compile(r"^https://[^\s]+\Z")
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")
_MINOR_VER_RE = re.compile(r"^(\d+)\.(\d+)\Z")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+\Z")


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


def _require_str_tuple(mapping: dict[str, Any], key: str, context: str) -> tuple[str, ...]:
    raw = mapping.get(key)
    if not isinstance(raw, list) or not raw or not all(isinstance(item, str) and item.strip() for item in raw):
        raise ValueError(f"{context}: {key!r} must be a non-empty list of strings.")
    return tuple(item.strip() for item in raw)


def parse_minor_version(value: str) -> tuple[int, int]:
    """Parse ``major.minor`` (e.g. ``8.4``) into a 2-tuple of integers."""
    match = _MINOR_VER_RE.match(value.strip())
    if match is None:
        raise ValueError(f"Expected major.minor version string, got {value!r}")
    return (int(match.group(1)), int(match.group(2)))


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
    for port_key in ("testHost", "website", "playwrightBrowser"):
        port_val = raw_ports.get(port_key)
        if not isinstance(port_val, int) or isinstance(port_val, bool) or not (1 <= port_val <= 65535):
            raise ValueError(f"{PROJECT_CONFIG_REL}.ports.{port_key} must be an integer TCP port (1-65535).")
        ports[port_key] = port_val

    raw_tc = raw.get("toolchain")
    if not isinstance(raw_tc, dict):
        raise ValueError(f"{PROJECT_CONFIG_REL}: 'toolchain' must be an object.")
    tc_ctx = f"{PROJECT_CONFIG_REL}.toolchain"
    php_min = _require_non_empty_str(raw_tc, "phpMin", tc_ctx)
    parse_minor_version(php_min)
    symfony_min = _require_non_empty_str(raw_tc, "symfonyMin", tc_ctx)
    parse_minor_version(symfony_min)
    node_major = raw_tc.get("nodeMajor")
    if not isinstance(node_major, int) or isinstance(node_major, bool) or node_major < 1:
        raise ValueError(f"{tc_ctx}.nodeMajor must be a positive integer.")
    ux_toolkit_min = _require_non_empty_str(raw_tc, "uxToolkitMin", tc_ctx)
    if not _SEMVER_RE.match(ux_toolkit_min):
        raise ValueError(f"{tc_ctx}.uxToolkitMin must use X.Y.Z format, got {ux_toolkit_min!r}")

    return {
        "version": 1,
        "org": org,
        "repo": repo,
        "branches": {"default": default_branch, "development": dev_branch},
        "docsUrl": docs_url,
        "repos": repos,
        "ports": ports,
        "toolchain": {
            "phpMin": php_min,
            "nodeMajor": node_major,
            "symfonyMin": symfony_min,
            "uxToolkitMin": ux_toolkit_min,
        },
    }


def load_kit_config(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and validate ``config/project/kit.json``."""
    raw = load_strict_json(config_path(KIT_CONFIG_REL, root))
    if not isinstance(raw, dict):
        raise ValueError(f"{KIT_CONFIG_REL} must contain a JSON object.")
    if raw.get("version") != 1:
        raise ValueError(f"{KIT_CONFIG_REL}: version must be 1.")

    allowed_root = _require_str_tuple(raw, "allowedRootFiles", KIT_CONFIG_REL)
    recipe_schema_url = _require_https_url(raw, "recipeSchemaUrl", KIT_CONFIG_REL)
    raw_cat_map = raw.get("defaultCategoryByType")
    if not isinstance(raw_cat_map, dict) or not raw_cat_map:
        raise ValueError(f"{KIT_CONFIG_REL}: 'defaultCategoryByType' must be a non-empty object.")
    cat_by_type: dict[str, str] = {}
    for recipe_type, cat in raw_cat_map.items():
        if not isinstance(recipe_type, str) or not recipe_type.strip() or not isinstance(cat, str) or not cat.strip():
            raise ValueError(f"{KIT_CONFIG_REL}.defaultCategoryByType: entries must map non-empty strings.")
        cat_by_type[recipe_type.strip()] = cat.strip()
    reserved_names = frozenset(_require_str_tuple(raw, "reservedTopLevelNames", KIT_CONFIG_REL))

    return {
        "version": 1,
        "allowedRootFiles": frozenset(allowed_root),
        "recipeSchemaUrl": recipe_schema_url,
        "defaultCategoryByType": cat_by_type,
        "reservedTopLevelNames": reserved_names,
    }


def load_browser_scope_config(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and validate ``config/ci/browser-scope.json``."""
    raw = load_strict_json(config_path(BROWSER_SCOPE_CONFIG_REL, root))
    if not isinstance(raw, dict):
        raise ValueError(f"{BROWSER_SCOPE_CONFIG_REL} must contain a JSON object.")
    if raw.get("version") != 1:
        raise ValueError(f"{BROWSER_SCOPE_CONFIG_REL}: version must be 1.")

    shards = raw.get("chromiumShards")
    if not isinstance(shards, int) or isinstance(shards, bool) or shards < 1:
        raise ValueError(f"{BROWSER_SCOPE_CONFIG_REL}: chromiumShards must be a positive integer.")

    return {
        "version": 1,
        "chromiumShards": shards,
        "foundationalRecipes": frozenset(_require_str_tuple(raw, "foundationalRecipes", BROWSER_SCOPE_CONFIG_REL)),
        "globalExactPaths": frozenset(_require_str_tuple(raw, "globalExactPaths", BROWSER_SCOPE_CONFIG_REL)),
        "globalPrefixes": _require_str_tuple(raw, "globalPrefixes", BROWSER_SCOPE_CONFIG_REL),
        "nonBrowserToolsExactPaths": frozenset(
            _require_str_tuple(raw, "nonBrowserToolsExactPaths", BROWSER_SCOPE_CONFIG_REL)
        ),
        "nonBrowserToolsPrefixes": _require_str_tuple(raw, "nonBrowserToolsPrefixes", BROWSER_SCOPE_CONFIG_REL),
        "nonBrowserConfigExactPaths": frozenset(
            _require_str_tuple(raw, "nonBrowserConfigExactPaths", BROWSER_SCOPE_CONFIG_REL)
        ),
        "nonBrowserGithubExactPaths": frozenset(
            _require_str_tuple(raw, "nonBrowserGithubExactPaths", BROWSER_SCOPE_CONFIG_REL)
        ),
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
    supported_backends = _require_str_tuple(serena, "supportedPhpBackends", s_ctx)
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
    pinned_files = _require_str_tuple(mate, "pinnedFiles", m_ctx)

    agy = raw.get("agy")
    if not isinstance(agy, dict):
        raise ValueError(f"{AGENT_SETUP_CONFIG_REL}: 'agy' must be an object.")
    agy_plugin_name = _require_non_empty_str(agy, "pluginName", f"{AGENT_SETUP_CONFIG_REL}.agy")

    generated_paths = _require_str_tuple(raw, "generatedPaths", AGENT_SETUP_CONFIG_REL)
    forbidden_tracked_paths = _require_str_tuple(raw, "forbiddenTrackedPaths", AGENT_SETUP_CONFIG_REL)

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
        "agy": {
            "pluginName": agy_plugin_name,
        },
        "generatedPaths": generated_paths,
        "forbiddenTrackedPaths": forbidden_tracked_paths,
    }


_TEST_INVENTORY_SECTION_KEYS: tuple[str, ...] = (
    "howToRead",
    "whichRecipesAreHere",
    "matrix",
    "pageGuard",
    "perRecipe",
    "testHost",
    "rulesAndTests",
    "trustControls",
    "releaseContracts",
    "knownGaps",
    "oauthIntegration",
)


def load_test_inventory_config(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and structurally pre-validate ``config/tests/inventory.json`` strictly."""
    path = config_path(TEST_INVENTORY_CONFIG_REL, root)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{TEST_INVENTORY_CONFIG_REL} must be a regular non-symlink file.")
    raw = load_strict_json(path)
    if not isinstance(raw, dict):
        raise ValueError(f"{TEST_INVENTORY_CONFIG_REL} must contain a JSON object.")
    version = raw.get("version")
    if isinstance(version, bool) or version != 1:
        raise ValueError(f"{TEST_INVENTORY_CONFIG_REL}: version must be 1.")
    for field in ("description", "title", "lead"):
        _require_non_empty_str(raw, field, TEST_INVENTORY_CONFIG_REL)
    for section in _TEST_INVENTORY_SECTION_KEYS:
        if not isinstance(raw.get(section), dict):
            raise ValueError(f"{TEST_INVENTORY_CONFIG_REL}: {section!r} must be a JSON object.")
    return raw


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


def validate_toolchain_parity(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Verify toolchain versions and shard counts in ``config/`` match Mago configs and CI workflows."""
    root_path = Path(root)
    problems: list[str] = []
    project = load_project_config(root_path)
    tc = project["toolchain"]
    php_min = tc["phpMin"]
    node_major = str(tc["nodeMajor"])
    ux_toolkit_min = tc["uxToolkitMin"]

    # 1. Mago PHP version parity.
    for mago_rel in ("mago.toml", "website/mago.toml"):
        mago_path = root_path / mago_rel
        if not mago_path.is_file():
            problems.append(f"{mago_rel}: missing file")
            continue
        match = re.search(r'^\s*php-version\s*=\s*"([^"]+)"', read_utf8(mago_path), re.MULTILINE)
        actual = match.group(1) if match else None
        if actual != php_min:
            problems.append(
                f"{mago_rel}: php-version is {actual!r}, expected {php_min!r} ({PROJECT_CONFIG_REL}.toolchain.phpMin)"
            )

    # 2. Workflow PHP_VERSION / UX_TOOLKIT_MINIMUM_VERSION / CHROMIUM_SHARDS / node-version parity.
    ci_yaml = read_utf8(root_path / ".github/workflows/ci.yml")
    browser_scope = load_browser_scope_config(root_path)
    for env_name, expected in (
        ("PHP_VERSION", php_min),
        ("UX_TOOLKIT_MINIMUM_VERSION", ux_toolkit_min),
        ("CHROMIUM_SHARDS", str(browser_scope["chromiumShards"])),
    ):
        match = re.search(rf"^\s*{env_name}:\s*['\"]?([^'\"\s#]+)['\"]?", ci_yaml, re.MULTILINE)
        actual = match.group(1) if match else None
        if actual != expected:
            problems.append(f".github/workflows/ci.yml: {env_name} is {actual!r}, expected {expected!r}")

    monthly_yaml = read_utf8(root_path / ".github/workflows/monthly.yml")
    m_php = re.search(r"^\s*PHP_VERSION:\s*['\"]?([^'\"\s#]+)['\"]?", monthly_yaml, re.MULTILINE)
    if (m_php.group(1) if m_php else None) != php_min:
        problems.append(f".github/workflows/monthly.yml: PHP_VERSION does not match {php_min!r}")

    pages_yaml = read_utf8(root_path / ".github/workflows/pages.yml")
    p_php = re.search(r"^\s*php-version:\s*['\"]?([^'\"\s#]+)['\"]?", pages_yaml, re.MULTILINE)
    if (p_php.group(1) if p_php else None) != php_min:
        problems.append(f".github/workflows/pages.yml: php-version does not match {php_min!r}")

    browser_port = str(project["ports"]["playwrightBrowser"])
    for wf_rel in (
        ".github/workflows/ci.yml",
        ".github/workflows/monthly.yml",
        ".github/workflows/release-checks.yml",
    ):
        wf_text = read_utf8(root_path / wf_rel)
        node_versions = re.findall(r"^\s*node-version:\s*['\"]?(\d+)['\"]?", wf_text, re.MULTILINE)
        if not node_versions or any(v != node_major for v in node_versions):
            problems.append(f"{wf_rel}: node-version entries {node_versions!r} do not all match {node_major!r}")
        pw_ports = re.findall(r"--port\s+(\d+)\s+--host\s+127\.0\.0\.1", wf_text)
        if not pw_ports or any(p != browser_port for p in pw_ports):
            problems.append(
                f"{wf_rel}: Playwright browser server ports {pw_ports!r} do not all match {browser_port!r}"
            )

    return problems


_CONFIG_ID_RE = re.compile(r"^config\.[a-z0-9-]+\.[a-z0-9-]+\Z")
_VALID_CONFIG_DOMAINS: frozenset[str] = frozenset({"project", "ci", "security", "tests", "tools", "website"})
_VALID_CONFIG_FORMATS: frozenset[str] = frozenset({"json", "neon"})


def load_config_index(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and validate ``config/index.json``."""
    raw = load_strict_json(config_path(INDEX_CONFIG_REL, root))
    if not isinstance(raw, dict):
        raise ValueError(f"{INDEX_CONFIG_REL} must contain a JSON object.")
    if raw.get("version") != 1:
        raise ValueError(f"{INDEX_CONFIG_REL}: version must be 1.")
    _require_non_empty_str(raw, "description", INDEX_CONFIG_REL)
    files = raw.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError(f"{INDEX_CONFIG_REL}: 'files' must be a non-empty JSON array.")

    normalized: list[dict[str, Any]] = []
    for idx, entry in enumerate(files):
        ctx = f"{INDEX_CONFIG_REL}.files[{idx}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{ctx}: must be a JSON object.")
        entry_id = _require_non_empty_str(entry, "id", ctx)
        if not _CONFIG_ID_RE.match(entry_id):
            raise ValueError(f"{ctx}: invalid id {entry_id!r} (expected config.<domain>.<name>)")
        entry_path = _require_non_empty_str(entry, "path", ctx)
        domain = _require_non_empty_str(entry, "domain", ctx)
        if domain not in _VALID_CONFIG_DOMAINS:
            raise ValueError(f"{ctx}: unsupported domain {domain!r}")
        fmt = _require_non_empty_str(entry, "format", ctx)
        if fmt not in _VALID_CONFIG_FORMATS:
            raise ValueError(f"{ctx}: unsupported format {fmt!r}")
        title = _require_non_empty_str(entry, "title", ctx)
        desc = _require_non_empty_str(entry, "description", ctx)
        docs = _require_str_tuple(entry, "docs", ctx)
        consumers = _require_str_tuple(entry, "consumers", ctx)
        enforced_by = _require_str_tuple(entry, "enforcedBy", ctx)
        raw_lanes = entry.get("ciLanes")
        if not isinstance(raw_lanes, list) or not all(isinstance(x, str) and x.strip() for x in raw_lanes):
            raise ValueError(f"{ctx}: 'ciLanes' must be a list of strings.")
        tags = _require_str_tuple(entry, "tags", ctx)
        exports_to_kit = entry.get("exportsToKit")
        public = entry.get("public")
        if not isinstance(exports_to_kit, bool) or not isinstance(public, bool):
            raise ValueError(f"{ctx}: 'exportsToKit' and 'public' must be booleans.")
        normalized.append(
            {
                "id": entry_id,
                "path": entry_path,
                "domain": domain,
                "format": fmt,
                "title": title,
                "description": desc,
                "docs": docs,
                "consumers": consumers,
                "enforcedBy": enforced_by,
                "ciLanes": tuple(x.strip() for x in raw_lanes),
                "tags": tags,
                "exportsToKit": exports_to_kit,
                "public": public,
            }
        )
    return {"version": 1, "description": raw["description"].strip(), "files": normalized}


def validate_config_index(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Verify ``config/index.json`` covers every config file with valid links and accurate CI lanes."""
    root_path = Path(root)
    problems: list[str] = []
    index = load_config_index(root_path)
    entries = index["files"]

    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for entry in entries:
        entry_id = entry["id"]
        rel_path = entry["path"]
        if entry_id in seen_ids:
            problems.append(f"{INDEX_CONFIG_REL}: duplicate id {entry_id!r}")
        seen_ids.add(entry_id)
        if rel_path in seen_paths:
            problems.append(f"{INDEX_CONFIG_REL}: duplicate path {rel_path!r}")
        seen_paths.add(rel_path)

        expected_prefix = f"config/{entry['domain']}/"
        if not rel_path.startswith(expected_prefix):
            problems.append(f"{INDEX_CONFIG_REL}: {entry_id} path {rel_path!r} must live under {expected_prefix!r}")
        if entry["exportsToKit"]:
            problems.append(f"{INDEX_CONFIG_REL}: {entry_id} must set exportsToKit=false (config/ is export-ignored)")

        for field_name, rel_list in (
            ("path", (rel_path,)),
            ("docs", entry["docs"]),
            ("consumers", entry["consumers"]),
            ("enforcedBy", entry["enforcedBy"]),
        ):
            for ref in rel_list:
                target = root_path / ref
                if not target.is_file() or target.is_symlink():
                    problems.append(f"{INDEX_CONFIG_REL}: {entry_id}.{field_name} references missing file {ref!r}")

    # Every file on disk under config/ (except config/index.json itself) must be indexed.
    config_root = root_path / "config"
    disk_files = sorted(
        p.relative_to(root_path).as_posix()
        for p in config_root.rglob("*")
        if p.is_file() and p.relative_to(root_path).as_posix() != INDEX_CONFIG_REL
    )
    for disk_rel in disk_files:
        if disk_rel not in seen_paths:
            problems.append(f"{INDEX_CONFIG_REL}: unindexed file on disk: {disk_rel!r}")

    # Cross-check each indexed config file's declared ciLanes against tools/ci-changes.sh.
    ci_changes = root_path / "tools" / "ci-changes.sh"
    if ci_changes.is_file():
        for entry in entries:
            proc = subprocess.run(
                ["bash", str(ci_changes)],
                cwd=root_path,
                input=entry["path"] + "\n",
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                problems.append(f"{INDEX_CONFIG_REL}: tools/ci-changes.sh failed for {entry['path']!r}")
                continue
            actual_lanes = sorted(
                line.split("=", 1)[0]
                for line in proc.stdout.splitlines()
                if line.endswith("=true")
            )
            declared_lanes = sorted(entry["ciLanes"])
            if actual_lanes != declared_lanes:
                problems.append(
                    f"{INDEX_CONFIG_REL}: {entry['id']} declares ciLanes={declared_lanes!r}, "
                    f"but tools/ci-changes.sh selects {actual_lanes!r}"
                )

    return problems
