"""Shared loader and documentation renderer for config/project/companions.json."""

import os
from pathlib import Path
import re
from typing import Any

from tools.lib.config import COMPANIONS_CONFIG_REL
from tools.lib.kit import REPO_ROOT, load_strict_json


def load_companions(root: str | os.PathLike[str] = REPO_ROOT) -> list[dict[str, Any]]:
    """Load declarative companion metadata from ``config/project/companions.json``.

    Derives canonical URLs and compiles stable trust-boundary regex patterns once.
    """
    raw = load_strict_json(Path(root) / COMPANIONS_CONFIG_REL)
    if not isinstance(raw, list):
        raise ValueError(f"{COMPANIONS_CONFIG_REL} must contain a JSON array.")

    companions: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError(f"{COMPANIONS_CONFIG_REL} entries must be JSON objects.")
        raw_docs_url = entry.get("docsUrl")
        docs_url = (
            (raw_docs_url if raw_docs_url.endswith("/") else f"{raw_docs_url}/")
            if isinstance(raw_docs_url, str) and raw_docs_url
            else None
        )
        package_name = entry["packageName"]
        repo = entry["repo"]
        docs_links = entry.get("docsLinks") or []
        boundary_patterns = entry.get("boundaryPatterns") or []
        companions.append(
            {
                **entry,
                "title": entry["title"] if entry.get("title") is not None else package_name,
                "docsUrl": docs_url,
                "llmsUrl": f"{docs_url}llms.txt" if docs_url else None,
                "llmsFullUrl": f"{docs_url}llms-full.txt" if docs_url else None,
                "links": (
                    [{"label": item["label"], "url": f"{docs_url}{item['path']}"} for item in docs_links]
                    if docs_url
                    else []
                ),
                "sourceUrl": f"https://github.com/{repo}",
                "packagistUrl": f"https://packagist.org/packages/{package_name}",
                "securityUrl": f"https://github.com/{repo}/security/advisories/new",
                "boundaryFields": [re.compile(pattern) for pattern in boundary_patterns],
            }
        )
    return companions


def replace_marked_block(markdown: str, marker_name: str, content: str, file_path: str) -> str:
    """Replace a ``<!-- <name>:start ... -->`` ... ``<!-- <name>:end -->`` block inside a Markdown document."""
    start_token = f"<!-- {marker_name}:start"
    end_token = f"<!-- {marker_name}:end -->"
    start_idx = markdown.find(start_token)
    end_idx = markdown.find(end_token)
    if start_idx < 0 or end_idx < start_idx:
        raise ValueError(f'{file_path} has no "{start_token}" … "{end_token}" pair.')
    return markdown[:start_idx] + content + markdown[end_idx + len(end_token) :]


def render_install_companions_block(companions: list[dict[str, Any]]) -> str:
    """Render the Markdown table and documentation links block for ``INSTALL.md`` (``## Optional companion packages``)."""
    lines = [
        f"<!-- companions:start: written by tools/llms_txt.py from {COMPANIONS_CONFIG_REL}; edit that file, then run it -->",
        "| Package | Canonical docs, source &amp; registry | Private security disclosure | Type, compatibility &amp; boundaries |",
        "| --- | --- | --- | --- |",
    ]
    for entry in companions:
        source_links_parts: list[str] = []
        if entry.get("docsUrl"):
            source_links_parts.append(f"[Docs]({entry['docsUrl']})")
        source_links_parts.append(f"[{entry['repo']}]({entry['sourceUrl']})")
        source_links_parts.append(f"[Packagist]({entry['packagistUrl']})")
        source_links = " · ".join(source_links_parts)
        summary = f" {entry['installSummary']}" if entry.get("installSummary") else ""
        details = (
            f"Composer `{entry['composerType']}` ({entry['installQualifier']}). "
            f"Tested on {entry['testedCompatibility']}.{summary}"
        )
        lines.append(
            f"| `{entry['packageName']}` | {source_links} | [Report privately]({entry['securityUrl']}) | {details} |"
        )

    guide_bullets: list[str] = []
    for entry in companions:
        if entry.get("docsUrl") and entry.get("links"):
            guides = " · ".join(f"[{link['label']}]({link['url']})" for link in entry["links"])
            guide_bullets.append(f"- **{entry['title']}** (`{entry['packageName']}`): {entry['role']} Guides: {guides}.")
    if guide_bullets:
        lines.append("")
        lines.extend(guide_bullets)
    lines.append("<!-- companions:end -->")
    return "\n".join(lines)


def render_security_companions_block(companions: list[dict[str, Any]]) -> str:
    """Render the Markdown bullet list block for ``SECURITY.md`` (``## Companion packages``)."""
    lines = [
        f"<!-- companions:start: written by tools/llms_txt.py from {COMPANIONS_CONFIG_REL}; edit that file, then run it -->",
    ]
    for entry in companions:
        lines.append(
            f"- **`{entry['packageName']}`** ([`{entry['repo']}`]({entry['sourceUrl']}), "
            f"[Packagist]({entry['packagistUrl']})) — Composer `{entry['composerType']}` {entry['securitySummary']}. "
            f"Report vulnerabilities privately at <{entry['securityUrl']}>."
        )
    lines.append("<!-- companions:end -->")
    return "\n".join(lines)


def render_llms_companions_lines(companions: list[dict[str, Any]] | None, handoff_url: str) -> list[str]:
    """Render the evergreen companion-package section for ``llms.txt``."""
    if not isinstance(companions, list) or not companions:
        return []
    lines = [
        "## Optional companion packages",
        "",
        f"Independent `require-dev` Composer packages with their own repositories, release schedules, and security boundaries (see [Optional companion packages]({handoff_url})):",
        "",
    ]
    for entry in companions:
        parts: list[str] = []
        if entry.get("docsUrl"):
            parts.append(f"[Docs]({entry['docsUrl']})")
        if entry.get("llmsUrl"):
            parts.append(f"[llms.txt]({entry['llmsUrl']})")
        if entry.get("llmsFullUrl"):
            parts.append(f"[llms-full.txt]({entry['llmsFullUrl']})")
        parts.append(f"[GitHub]({entry['sourceUrl']})")
        parts.append(f"[Packagist]({entry['packagistUrl']})")
        lead = entry["role"] if entry.get("role") is not None else f"Composer `{entry['composerType']}` companion package."
        lines.append(
            f"- **{entry['title']}** (`{entry['packageName']}`, Composer `{entry['composerType']}`): "
            f"{lead} {' · '.join(parts)}"
        )
    lines.append("")
    return lines
