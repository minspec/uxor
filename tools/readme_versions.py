#!/usr/bin/env python3
"""Each recipe's README states the dependencies its manifest.json declares via `::: installation`.

Checks that every recipe README includes a `::: installation` directive outside fenced code blocks
and writes no hand-maintained table with a Version column outside fenced code blocks.

Usage:
  python3 -I -B tools/readme_versions.py
"""

from pathlib import Path
import re
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, list_recipes, read_utf8  # noqa: E402
from tools.lib.markdown import scan_markdown  # noqa: E402

_INSTALLATION_LINE_RE = re.compile(r"^::: installation[ \t]*\Z")
_DELIMITER_ROW_RE = re.compile(r"^\s*\|?\s*:?-+")


def unfenced(readme: str) -> list[dict[str, object]]:
    """The README's lines outside fenced code blocks (``` or ~~~), with their line numbers."""
    kept: list[dict[str, object]] = []
    scan_markdown(readme, on_prose_line=lambda text, line: kept.append({"line": line, "text": text}))
    return kept


def _cells(text: str) -> list[str]:
    stripped = text.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip().lower() for cell in stripped.split("|")]


def check_readme(recipe: str, readme: str) -> list[str]:
    """Return problems for a recipe's README, empty when it renders its manifest and writes no version."""
    lines = unfenced(readme)
    where = f"{recipe}/README.md"
    problems: list[str] = []

    if not any(_INSTALLATION_LINE_RE.match(str(item["text"])) is not None for item in lines):
        problems.append(
            f'{where}: no "::: installation" line: add one, so the toolkit renders {recipe}/manifest.json\'s dependencies.'
        )

    for idx, item in enumerate(lines):
        line_num = int(item["line"])  # type: ignore[arg-type]
        text = str(item["text"])
        next_item = lines[idx + 1] if idx + 1 < len(lines) else None
        if (
            text.strip().startswith("|")
            and "version" in _cells(text)
            and next_item is not None
            and int(next_item["line"]) == line_num + 1  # type: ignore[arg-type]
            and _DELIMITER_ROW_RE.match(str(next_item["text"])) is not None
        ):
            problems.append(
                f'{where}:{line_num}: a table with a Version column: versions come from {recipe}/manifest.json '
                'through "::: installation", remove it.'
            )

    return problems


def main() -> int:
    root = Path(REPO_ROOT)
    recipes = list_recipes(root)
    problems: list[str] = []
    for recipe in recipes:
        readme_path = root / recipe / "README.md"
        if not readme_path.exists():
            problems.append(f"{recipe}/README.md: missing.")
            continue
        problems.extend(check_readme(recipe, read_utf8(readme_path)))

    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(
            f'\n{len(problems)} README version problem(s): the manifests are the truth, render them with "::: installation".',
            file=sys.stderr,
        )
        return 1

    print(
        f'README versions come from the manifests: {len(recipes)} recipes render "::: installation" and write no version table.'
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
