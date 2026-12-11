"""Shared repository and recipe filesystem discovery and strict JSON helpers."""

from collections.abc import Callable, Iterable
import json
import os
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# Top-level directories skipped when scanning repository-wide documentation or assets.
DEFAULT_IGNORED_DIRS: tuple[str, ...] = (
    "test-host",
    "node_modules",
    "vendor",
    "test-results",
    "playwright-report",
    "playwright-results",
)


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def loads_strict_json(text: str) -> Any:
    """Parse strict RFC 8259 JSON, rejecting NaN, Infinity, and -Infinity."""
    return json.loads(text, parse_constant=_reject_json_constant)


def load_strict_json(path: str | os.PathLike[str]) -> Any:
    """Read and parse a UTF-8 JSON file strictly, rejecting NaN and Infinity."""
    return loads_strict_json(read_utf8(path))


def dumps_strict_json(value: Any, *, indent: int | None = None) -> str:
    """Serialize strict RFC 8259 JSON, refusing to emit NaN or Infinity."""
    return json.dumps(value, indent=indent, ensure_ascii=False, allow_nan=False)


def read_utf8(path: str | os.PathLike[str]) -> str:
    """Read a UTF-8 file preserving exact line endings."""
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def write_utf8(path: str | os.PathLike[str], content: str) -> None:
    """Write a UTF-8 file preserving exact line endings."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as fh:
        fh.write(content)


def list_recipes(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Sorted names of every top-level recipe directory (containing ``manifest.json``) under ``root``."""
    root_path = Path(root)
    recipes: list[str] = []
    with os.scandir(root_path) as entries:
        for entry in entries:
            if not entry.is_dir(follow_symlinks=False):
                continue
            manifest = Path(entry.path) / "manifest.json"
            if manifest.is_file() and not manifest.is_symlink():
                recipes.append(entry.name)
    recipes.sort()
    return recipes


def walk_files(
    root: str | os.PathLike[str],
    directory: str = "",
    predicate: Callable[[str, str], bool] | None = None,
    *,
    skip_dirs: Iterable[str] = (),
    skip_dot_dirs: bool = False,
    include_dot_dirs: Iterable[str] = (),
    skip_dot_files: bool = False,
) -> list[str]:
    """Recursively walk ``directory`` relative to ``root``, returning sorted POSIX relative paths.

    Symlinks are never followed and are skipped (matching non-following directory traversal).
    """
    root_path = Path(root)
    start = root_path / directory if directory else root_path
    if not start.exists() or start.is_symlink() or not start.is_dir():
        return []

    skip_dir_set = set(skip_dirs)
    include_dot_dir_set = set(include_dot_dirs)
    check = predicate if predicate is not None else (lambda _rel, _name: True)

    def _walk(rel_dir: str) -> list[str]:
        abs_dir = root_path / rel_dir if rel_dir else root_path
        found: list[str] = []
        with os.scandir(abs_dir) as entries:
            for entry in entries:
                if entry.is_symlink():
                    continue
                rel_path = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in skip_dir_set:
                        continue
                    if skip_dot_dirs and entry.name.startswith(".") and entry.name not in include_dot_dir_set:
                        continue
                    found.extend(_walk(rel_path))
                elif entry.is_file(follow_symlinks=False):
                    if skip_dot_files and entry.name.startswith("."):
                        continue
                    if check(rel_path, entry.name):
                        found.append(rel_path)
        return found

    return sorted(_walk(directory))


def list_markdown_files(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """All repository Markdown files outside test-host/build/vendor directories (keeping ``.github/``)."""
    return walk_files(
        root,
        "",
        lambda path, _name: path.endswith(".md"),
        skip_dirs=DEFAULT_IGNORED_DIRS,
        skip_dot_dirs=True,
        include_dot_dirs=(".github",),
    )


def list_recipe_files(
    root: str | os.PathLike[str],
    subdir: str,
    predicate: Callable[[str, str], bool] | None = None,
    *,
    skip_dirs: Iterable[str] = (),
    skip_dot_dirs: bool = False,
    include_dot_dirs: Iterable[str] = (),
    skip_dot_files: bool = False,
) -> list[str]:
    """All files under ``<recipe>/<subdir>/`` across every recipe in ``root`` matching ``predicate``."""
    found: list[str] = []
    for recipe in list_recipes(root):
        found.extend(
            walk_files(
                root,
                f"{recipe}/{subdir}",
                predicate,
                skip_dirs=skip_dirs,
                skip_dot_dirs=skip_dot_dirs,
                include_dot_dirs=include_dot_dirs,
                skip_dot_files=skip_dot_files,
            )
        )
    found.sort()
    return found
