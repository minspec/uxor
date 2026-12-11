#!/usr/bin/env python3
"""Fails when a file names this kit's repository by a URL whose repository name differs in case.

Checks `https://github.com/<owner>/<repo>...`, `https://raw.githubusercontent.com/<owner>/<repo>/...`,
and `https://<owner>.github.io/<repo>/` against `manifest.json`'s homepage. Owners compare in any
case, as GitHub reads them.

Usage:
  python3 -I -B tools/name_check.py                 # this repository
  python3 -I -B tools/name_check.py --root <dir>    # another kit (the tests' scratch kits)
"""

import os
from pathlib import Path
import re
import stat
import subprocess
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.kit_identity import kit_identity  # noqa: E402
from tools.lib.kit import REPO_ROOT, load_strict_json  # noqa: E402

# Dependencies and build output, never the kit's own text
_SKIPPED: frozenset[str] = frozenset(
    {".git", "node_modules", "vendor", "var", "test-results", "playwright-report", "playwright-results"}
)

_REPO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)"),
    re.compile(r"https?://raw\.githubusercontent\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)"),
)
_PAGES_PATTERN = re.compile(r"https?://([A-Za-z0-9-]+)\.github\.io/([A-Za-z0-9._-]+)")
_CHANGELOG_RELEASE_RE = re.compile(r"^## \[\d+\.\d+\.\d+\]")
_CHANGELOG_LINK_REF_RE = re.compile(r"^\[[^\]]+\]: ")


def _walk(root: Path, directory: Path) -> list[str]:
    found: list[str] = []
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.name in _SKIPPED or entry.is_symlink():
                continue
            entry_path = Path(entry.path)
            if entry.is_dir(follow_symlinks=False):
                found.extend(_walk(root, entry_path))
            elif entry.is_file(follow_symlinks=False):
                found.append(entry_path.relative_to(root).as_posix())
    return found


def _collect_files(root: Path) -> list[str]:
    if (root / ".git").exists():
        listed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            check=True,
            capture_output=True,
        ).stdout.decode("utf-8")
        return [
            path
            for path in listed.split("\0")
            if path and not any(part in _SKIPPED for part in path.split("/"))
        ]
    return _walk(root, root)


def _stale_urls(line: str, owner_lower: str, repo: str) -> list[str]:
    found: list[str] = []
    repo_lower = repo.lower()

    def _consider(url: str, url_owner: str, url_repo: str) -> None:
        name = re.sub(r"\.+\Z", "", re.sub(r"\.git\Z", "", url_repo))
        if url_owner.lower() == owner_lower and name.lower() == repo_lower and name != repo:
            found.append(url)

    for pattern in _REPO_PATTERNS:
        for match in pattern.finditer(line):
            _consider(match.group(0), match.group(1), match.group(2))
    for match in _PAGES_PATTERN.finditer(line):
        _consider(match.group(0), match.group(1), match.group(2))
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--root" in args:
        idx = args.index("--root")
        raw_root = args[idx + 1] if idx + 1 < len(args) else ""
        root = Path(raw_root).resolve() if raw_root else Path.cwd()
    else:
        root = Path(REPO_ROOT)

    try:
        kit = kit_identity(load_strict_json(root / "manifest.json"))
    except Exception as exc:
        print(f"name-check: {exc}", file=sys.stderr)
        return 1

    owner_lower = kit["owner"].lower()
    repo = kit["repo"]
    problems: list[str] = []

    for rel_path in sorted(_collect_files(root)):
        absolute = root / rel_path
        try:
            st = os.lstat(absolute)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue  # deleted in the working tree or symlink
        content = absolute.read_bytes()
        if b"\x00" in content:
            continue  # binary
        history = False
        for idx, line in enumerate(content.decode("utf-8", errors="replace").split("\n")):
            if rel_path == "CHANGELOG.md":
                if _CHANGELOG_RELEASE_RE.match(line) is not None:
                    history = True
                if history and _CHANGELOG_LINK_REF_RE.match(line) is None:
                    continue
            for url in _stale_urls(line, owner_lower, repo):
                problems.append(f"{rel_path}:{idx + 1}: {url}")

    if problems:
        print(
            f"URLs of the kit's repository that are not manifest.json's homepage ({kit['homepage']}):",
            file=sys.stderr,
        )
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print("Point each one at the homepage (its owner and repository name, as written there).", file=sys.stderr)
        return 1

    print(f"name-check: every URL of the kit's repository is {kit['homepage']} ({kit['name']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
