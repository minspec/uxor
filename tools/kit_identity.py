"""The kit's name and repository, read from manifest.json.

Reads ``name`` (the display name) and ``homepage`` (the GitHub repository,
``https://github.com/<owner>/<repo>``). Tools that print or check either read
them here, so a rename is ``manifest.json``, the repository's own rename, then
``python3 -I -B tools/name_check.py`` for the markdown that keeps literal URLs.
"""

import os
from pathlib import Path
import re
from typing import Any

from tools.lib.kit import REPO_ROOT, load_strict_json

_HOMEPAGE_RE = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)\Z")


def kit_identity(manifest: dict[str, Any]) -> dict[str, Any]:
    """Extract canonical repository coordinates from a parsed ``manifest.json`` dict."""
    name = manifest.get("name") if isinstance(manifest, dict) and isinstance(manifest.get("name"), str) else ""
    homepage = (
        manifest.get("homepage") if isinstance(manifest, dict) and isinstance(manifest.get("homepage"), str) else ""
    )
    match = _HOMEPAGE_RE.match(homepage)
    if not name or match is None:
        raise ValueError(
            f'manifest.json needs a "name" and a "homepage" of the form https://github.com/<owner>/<repo> '
            f'(homepage: "{homepage}").'
        )
    owner, repo = match.group(1), match.group(2)
    return {
        "name": name,
        "homepage": homepage,
        "owner": owner,
        "repo": repo,
        "slug": f"{owner}/{repo}",
        # GitHub Pages serves a project site at https://<owner>.github.io/<repo>/ (the owner lowercased)
        "pages": f"https://{owner.lower()}.github.io/{repo}/",
        "raw": lambda ref: f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}",
    }


def read_kit_identity(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Read and parse ``manifest.json`` under ``root`` and return its kit identity."""
    return kit_identity(load_strict_json(Path(root) / "manifest.json"))
