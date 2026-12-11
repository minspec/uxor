#!/usr/bin/env python3
"""Static companion-package boundary and readiness verification.

Read-only: never installs or executes companion packages.

Usage:
  python3 -I -B tools/check_companions.py            # offline structural Markdown & policy checks
  python3 -I -B tools/check_companions.py --live     # offline checks + Packagist & GitHub private-reporting checks
"""

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.companions import load_companions  # noqa: E402
from tools.lib.kit import REPO_ROOT, loads_strict_json, read_utf8  # noqa: E402

COMPANION_POLICY: list[dict[str, Any]] = load_companions(REPO_ROOT)

# Non-instructional historical/planning documents exempt from per-file handoff-link requirements
# (they are still checked for stale version-matched claims).
_HISTORICAL_DOC_RE = re.compile(r"^CHANGELOG\.md\Z")

ALLOWED_LIVE_HOSTS: frozenset[str] = frozenset({"api.github.com", "packagist.org", "repo.packagist.org"})

_MD_LINK_RE = re.compile(r"\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))\s*\)")
_AUTOLINK_RE = re.compile(r"<(https?://[^>\s]+)>")
_HTTP_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)
_H2_RE = re.compile(r"^##\s+")
_INSTALL_HEADING_RE = re.compile(r"^##\s+Optional companion packages\s*\Z")
_SECURITY_HEADING_RE = re.compile(r"^##\s+Companion packages\s*\Z")
_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?\Z")
_PACKAGE_HEADER_RE = re.compile(r"^Package\Z", re.IGNORECASE)
_PACKAGE_CELL_RE = re.compile(r"^`([a-z0-9._-]+/[a-z0-9._-]+)`\Z", re.IGNORECASE)
_SECURITY_ITEM_RE = re.compile(r"^-\s+\*\*`([a-z0-9._-]+/[a-z0-9._-]+)`\*\*(.*)\Z", re.IGNORECASE)
_COMPAT_PHP_RE = re.compile(r"PHP\s*8\.4", re.IGNORECASE)
_COMPAT_SYMFONY_RE = re.compile(r"Symfony\s*7\.4", re.IGNORECASE)
_NO_PLUGIN_RE = re.compile(r"no install-time Composer plugin", re.IGNORECASE)
_COMPANION_ACTION_RE = re.compile(
    r"\b(?:xormania/php-xor|composer\s+require\b[^\n]*xormania/uxor|"
    r"vendor/bin/(?:uxor|php-xor)(?:-[a-z0-9-]+)?|extra\.php-xor\b|php_xor_[a-z0-9_]+)\b"
)
_VERSION_MATCHED_RE = re.compile(r"\b(?:version-matched|shared[- ]version)\b", re.IGNORECASE)
_STABLE_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?\Z")


def _normalize_http_url(raw: str) -> str | None:
    try:
        parsed = urllib.parse.urlsplit(raw)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https") or not parsed.netloc:
            return None
        hostname = parsed.hostname
        if not hostname:
            return None
        port = parsed.port
    except ValueError:
        return None

    host = hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    netloc = f"{host}:{port}" if port is not None and port != default_port else host
    path = parsed.path or "/"
    return urllib.parse.urlunsplit((scheme, netloc, path, parsed.query, parsed.fragment))


def extract_markdown_targets(markdown: str) -> dict[str, set[str]]:
    urls: set[str] = set()
    relative_targets: set[str] = set()
    for match in _MD_LINK_RE.finditer(markdown):
        raw = (match.group(1) if match.group(1) is not None else match.group(2)).strip()
        if _HTTP_SCHEME_RE.match(raw) is not None:
            normalized = _normalize_http_url(raw)
            if normalized is not None:
                urls.add(normalized)
        else:
            relative_targets.add(raw)
    for match in _AUTOLINK_RE.finditer(markdown):
        normalized = _normalize_http_url(match.group(1))
        if normalized is not None:
            urls.add(normalized)
    return {"urls": urls, "relativeTargets": relative_targets}


def _extract_section(markdown: str, heading_re: re.Pattern[str]) -> str | None:
    lines = re.split(r"\r?\n", markdown)
    start = next((idx for idx, line in enumerate(lines) if heading_re.match(line) is not None), -1)
    if start < 0:
        return None
    body: list[str] = []
    for line in lines[start + 1 :]:
        if _H2_RE.match(line) is not None:
            break
        body.append(line)
    return "\n".join(body)


def parse_install_companion_rows(markdown: str) -> dict[str, Any]:
    section = _extract_section(markdown, _INSTALL_HEADING_RE)
    if section is None:
        return {"sectionFound": False, "rows": {}, "duplicates": []}

    rows: dict[str, dict[str, str]] = {}
    duplicates: list[str] = []
    for line in re.split(r"\r?\n", section):
        trimmed = line.strip()
        if not trimmed.startswith("|") or not trimmed.endswith("|"):
            continue
        cells = [cell.strip() for cell in trimmed[1:-1].split("|")]
        if len(cells) < 4:
            continue
        if all(_SEPARATOR_CELL_RE.match(cell) is not None for cell in cells):
            continue
        if _PACKAGE_HEADER_RE.match(cells[0]) is not None:
            continue
        pkg_match = _PACKAGE_CELL_RE.match(cells[0])
        if pkg_match is None:
            continue
        package_name = pkg_match.group(1)
        if package_name in rows:
            duplicates.append(package_name)
            continue
        rows[package_name] = {
            "packageName": package_name,
            "sourceCell": cells[1],
            "securityCell": cells[2],
            "detailsCell": " | ".join(cells[3:]),
            "raw": trimmed,
        }
    return {"sectionFound": True, "rows": rows, "duplicates": duplicates}


def parse_security_companion_entries(markdown: str) -> dict[str, Any]:
    section = _extract_section(markdown, _SECURITY_HEADING_RE)
    if section is None:
        return {"sectionFound": False, "entries": {}, "duplicates": []}

    entries: dict[str, dict[str, str]] = {}
    duplicates: list[str] = []
    current: dict[str, Any] | None = None

    def _flush() -> None:
        nonlocal current
        if current is None:
            return
        text = "\n".join(current["lines"])
        package_name = current["packageName"]
        if package_name in entries:
            duplicates.append(package_name)
        else:
            entries[package_name] = {"packageName": package_name, "text": text}
        current = None

    for line in re.split(r"\r?\n", section):
        item_match = _SECURITY_ITEM_RE.match(line)
        if item_match is not None:
            _flush()
            current = {"packageName": item_match.group(1), "lines": [line]}
        elif current is not None:
            if line.strip() == "" or re.match(r"^-\s+", line) is not None or re.match(r"^\s+", line) is None:
                _flush()
            else:
                current["lines"].append(line)
    _flush()

    return {"sectionFound": True, "entries": entries, "duplicates": duplicates}


def companion_docs_policy_problems(docs_by_path: Mapping[str, str]) -> list[str]:
    problems: list[str] = []
    install = docs_by_path.get("INSTALL.md", "")
    security = docs_by_path.get("SECURITY.md", "")

    parsed_install = parse_install_companion_rows(install)
    if not parsed_install["sectionFound"]:
        problems.append('INSTALL.md missing "## Optional companion packages" section')
    for dup in parsed_install["duplicates"]:
        problems.append(f"INSTALL.md has duplicate companion row for {dup}")

    parsed_security = parse_security_companion_entries(security)
    if not parsed_security["sectionFound"]:
        problems.append('SECURITY.md missing "## Companion packages" section')
    for dup in parsed_security["duplicates"]:
        problems.append(f"SECURITY.md has duplicate companion entry for {dup}")

    expected_names = {entry["packageName"] for entry in COMPANION_POLICY}
    for name in parsed_install["rows"]:
        if name not in expected_names:
            problems.append(f"INSTALL.md lists undeclared companion package {name}")
    for name in parsed_security["entries"]:
        if name not in expected_names:
            problems.append(f"SECURITY.md lists undeclared companion package {name}")

    for entry in COMPANION_POLICY:
        package_name = entry["packageName"]
        install_row = parsed_install["rows"].get(package_name)
        if install_row is None:
            problems.append(f"INSTALL.md missing companion table row for {package_name}")
        else:
            source_urls = extract_markdown_targets(install_row["sourceCell"])["urls"]
            security_urls = extract_markdown_targets(install_row["securityCell"])["urls"]
            if entry.get("docsUrl") and entry["docsUrl"] not in source_urls:
                problems.append(f"INSTALL.md row for {package_name} missing documentation site: {entry['docsUrl']}")
            if entry["sourceUrl"] not in source_urls:
                problems.append(f"INSTALL.md row for {package_name} missing canonical source: {entry['sourceUrl']}")
            if entry["packagistUrl"] not in source_urls:
                problems.append(f"INSTALL.md row for {package_name} missing Packagist registry: {entry['packagistUrl']}")
            if entry["securityUrl"] not in security_urls:
                problems.append(
                    f"INSTALL.md row for {package_name} missing private security disclosure: {entry['securityUrl']}"
                )
            composer_type = entry["composerType"]
            if re.search(rf"`{re.escape(composer_type)}`", install_row["detailsCell"]) is None:
                problems.append(f"INSTALL.md row for {package_name} missing Composer type `{composer_type}`")
            if (
                _COMPAT_PHP_RE.search(install_row["detailsCell"]) is None
                or _COMPAT_SYMFONY_RE.search(install_row["detailsCell"]) is None
            ):
                problems.append(f"INSTALL.md row for {package_name} missing tested compatibility")
            for pattern in entry["boundaryFields"]:
                if pattern.search(install_row["detailsCell"]) is None:
                    problems.append(
                        f"INSTALL.md row for {package_name} missing boundary/trust field matching /{pattern.pattern}/"
                    )
            required_plugins = entry.get("requiredComposerPlugins") or []
            if required_plugins and _NO_PLUGIN_RE.search(install_row["detailsCell"]) is not None:
                problems.append(
                    f"INSTALL.md row for {package_name} falsely claims no install-time Composer plugin "
                    f"despite requiring {', '.join(required_plugins)}"
                )

        security_entry = parsed_security["entries"].get(package_name)
        if security_entry is None:
            problems.append(f"SECURITY.md missing companion entry for {package_name}")
        else:
            entry_urls = extract_markdown_targets(security_entry["text"])["urls"]
            for label, value in (
                ("canonical source", entry["sourceUrl"]),
                ("Packagist registry", entry["packagistUrl"]),
                ("private security disclosure", entry["securityUrl"]),
            ):
                if value not in entry_urls:
                    problems.append(f"SECURITY.md entry for {package_name} missing {label}: {value}")
            composer_type = entry["composerType"]
            if re.search(rf"`{re.escape(composer_type)}`", security_entry["text"]) is None:
                problems.append(f"SECURITY.md entry for {package_name} missing Composer type `{composer_type}`")

    for path, text in docs_by_path.items():
        if _VERSION_MATCHED_RE.search(text) is not None:
            problems.append(f"{path} must not claim shared/version-matched companion versioning")

        if path in ("INSTALL.md", "SECURITY.md") or _HISTORICAL_DOC_RE.match(path) is not None:
            continue
        if _COMPANION_ACTION_RE.search(text) is not None:
            targets = extract_markdown_targets(text)
            links_handoff = any(
                target.endswith("INSTALL.md#optional-companion-packages")
                or target.endswith("SECURITY.md#companion-packages")
                for target in targets["relativeTargets"]
            ) or all(entry["securityUrl"] in targets["urls"] for entry in COMPANION_POLICY)
            if not links_handoff:
                problems.append(
                    f"{path} advertises executable companion tooling without linking its trust/security handoff"
                )

    return problems


def _normalize_github_repo_url(url: Any) -> str:
    if not isinstance(url, str):
        return ""
    return re.sub(r"/+\Z", "", re.sub(r"\.git\Z", "", url.strip(), flags=re.IGNORECASE))


def parse_stable_semver(version: Any) -> list[int] | None:
    if not isinstance(version, str):
        return None
    match = _STABLE_SEMVER_RE.match(version.strip())
    if match is None:
        return None
    return [
        int(match.group(1), 10),
        int(match.group(2), 10),
        int(match.group(3), 10) if match.group(3) is not None else 0,
        int(match.group(4), 10) if match.group(4) is not None else 0,
    ]


def expand_packagist_p2_versions(raw_versions: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_versions, list):
        return []
    expanded: list[dict[str, Any]] = []
    prev: dict[str, Any] = {}
    for item in raw_versions:
        if not isinstance(item, dict):
            continue
        nxt = dict(prev)
        for key, value in item.items():
            if value == "__unset":
                nxt.pop(key, None)
            else:
                nxt[key] = value
        expanded.append(nxt)
        prev = nxt
    return expanded


def validate_companion_live_state(entry: dict[str, Any], observed: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    package_name = entry["packageName"]
    prefix = f"{package_name} ({entry['repo']})"

    packagist_json = observed.get("packagistJson")
    if not isinstance(packagist_json, dict) or not isinstance(packagist_json.get("package"), dict):
        problems.append(f"{prefix}: Packagist package metadata unavailable for {entry['packagistUrl']}")
    else:
        pkg = packagist_json["package"]
        if pkg.get("name") != package_name:
            problems.append(
                f"{prefix}: Packagist package name is {json.dumps(pkg.get('name'), ensure_ascii=False)}, "
                f"expected {json.dumps(package_name, ensure_ascii=False)}"
            )
        expected_repo = _normalize_github_repo_url(entry["sourceUrl"])
        if _normalize_github_repo_url(pkg.get("repository")) != expected_repo:
            problems.append(
                f"{prefix}: Packagist repository is {json.dumps(pkg.get('repository'), ensure_ascii=False)}, "
                f"expected {json.dumps(entry['sourceUrl'], ensure_ascii=False)}"
            )
        if pkg.get("abandoned"):
            problems.append(f"{prefix}: Packagist package is marked abandoned")

        p2_json = observed.get("packagistP2Json")
        p2_packages = p2_json.get("packages") if isinstance(p2_json, dict) else None
        p2_raw = p2_packages.get(package_name) if isinstance(p2_packages, dict) else None
        p2_list = expand_packagist_p2_versions(p2_raw)
        stable_versions = [item for item in p2_list if parse_stable_semver(item.get("version")) is not None]

        def _version_source(item: dict[str, Any]) -> str:
            src = item.get("source")
            src_url = src.get("url") if isinstance(src, dict) else None
            return _normalize_github_repo_url(src_url or pkg.get("repository"))

        matching_stable = [item for item in stable_versions if _version_source(item) == expected_repo]
        if not p2_list:
            problems.append(
                f"{prefix}: Packagist Composer v2 metadata (repo.packagist.org/p2/{package_name}.json) publishes no releases"
            )
        elif not matching_stable:
            listed = ", ".join(
                f"{item.get('version')} ({_version_source(item) or 'unknown'})" for item in stable_versions
            ) or "none"
            problems.append(
                f"{prefix}: no published stable Packagist release from {expected_repo} (published stable: {listed})"
            )

    pvr = observed.get("privateReportingJson")
    if not isinstance(pvr, dict) or pvr.get("enabled") is not True:
        problems.append(f"{prefix}: GitHub private vulnerability reporting is not enabled ({entry['securityUrl']})")

    return problems


def load_tracked_markdown(directory: str | os.PathLike[str] = REPO_ROOT) -> dict[str, str]:
    root_path = Path(directory)
    result = subprocess.run(
        ["git", "ls-files", "-z", "*.md"],
        cwd=root_path,
        check=True,
        capture_output=True,
    )
    docs_by_path: dict[str, str] = {}
    for rel in result.stdout.decode("utf-8").split("\0"):
        if not rel:
            continue
        full = root_path / rel
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        docs_by_path[rel] = read_utf8(full)
    return docs_by_path


def _assert_allowed_url(url: str) -> urllib.parse.SplitResult:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_LIVE_HOSTS:
        raise ValueError(f"Refusing disallowed URL: {url}")
    return parsed


class _AllowedHostRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        target = urllib.parse.urljoin(req.full_url, newurl)
        _assert_allowed_url(target)
        redirected = super().redirect_request(req, fp, code, msg, headers, target)
        if redirected is not None and urllib.parse.urlsplit(target).hostname != "api.github.com":
            redirected.remove_header("Authorization")
            redirected.remove_header("X-GitHub-Api-Version")
        return redirected


_LIVE_OPENER = urllib.request.build_opener(_AllowedHostRedirectHandler)


def _fetch_json(url: str, *, token: str = "", accept: str | None = None) -> dict[str, Any]:
    parsed = _assert_allowed_url(url)
    headers = {
        "Accept": accept or ("application/vnd.github+json" if parsed.hostname == "api.github.com" else "application/json"),
        "User-Agent": "xormania-uxor-companion-check",
    }
    if parsed.hostname == "api.github.com" and token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    req = urllib.request.Request(url, headers=headers)
    try:
        with _LIVE_OPENER.open(req, timeout=15) as response:
            status = getattr(response, "status", 200)
            body = response.read().decode("utf-8")
            return {"ok": 200 <= status < 300, "status": status, "json": loads_strict_json(body)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "json": None}


def check_companions_live(*, token: str | None = None) -> list[str]:
    active_token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "") if token is None else token
    problems: list[str] = []
    for entry in COMPANION_POLICY:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_packagist = pool.submit(_fetch_json, f"https://packagist.org/packages/{entry['packageName']}.json")
            f_p2 = pool.submit(_fetch_json, f"https://repo.packagist.org/p2/{entry['packageName']}.json")
            f_pvr = pool.submit(
                _fetch_json,
                f"https://api.github.com/repos/{entry['repo']}/private-vulnerability-reporting",
                token=active_token,
            )
            packagist_res = f_packagist.result()
            packagist_p2_res = f_p2.result()
            pvr_res = f_pvr.result()
        problems.extend(
            validate_companion_live_state(
                entry,
                {
                    "packagistJson": packagist_res["json"] if packagist_res["ok"] else None,
                    "packagistP2Json": packagist_p2_res["json"] if packagist_p2_res["ok"] else None,
                    "privateReportingJson": pvr_res["json"] if pvr_res["ok"] else {"enabled": False, "status": pvr_res["status"]},
                },
            )
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    live = "--live" in args
    try:
        docs_by_path = load_tracked_markdown(REPO_ROOT)
        problems = companion_docs_policy_problems(docs_by_path)
        if live:
            problems.extend(check_companions_live())
    except Exception as exc:
        print(f"companion check failed: {exc}", file=sys.stderr)
        return 1

    if problems:
        for problem in problems:
            print(f"companion check: {problem}", file=sys.stderr)
        return 1
    mode = "; live companion metadata verified" if live else "; offline"
    print(f"companion check passed ({len(docs_by_path)} tracked Markdown files{mode}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
