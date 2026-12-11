#!/usr/bin/env python3
"""Each relative import in a recipe's JavaScript names a file that ``ux:install <recipe>`` installs:
one the recipe itself copies, or one a recipe of its ``dependencies.recipe`` copies (at any depth,
as the toolkit resolves them).

The kit lint checks package imports against ``npm`` and ``importmap``, and skips relative ones; a
missing file would only show in the browser of an app that installed the recipe without the one
shipping it (the test host copies every recipe). Paths are compared where ``copy-files`` puts them
in the app, so ``../lib/x.js`` from ``assets/controllers/`` is ``assets/lib/x.js``.

Usage:
  python3 -I -B tools/recipe_imports.py
"""

from collections.abc import Mapping
import os
from pathlib import Path
import posixpath
import re
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, list_recipes, load_strict_json, read_utf8  # noqa: E402

# Static `import ... from '...'`, a bare `import '...'`, `export ... from '...'` and `import('...')`,
# with a relative path (after decoding JS string escapes such as \uXXXX, \u{...}, and \xXX).
_IMPORT_RE = re.compile(
    r"""(?:\bimport\s*(?:[\w\s{},*$]+?\s*from\s*)?|\bexport\s*(?:\*(?:\s*as\s+\w+)?|\{[^}]*\})\s*from\s*)(['"`])((?:\\.|(?!\1)[^\\\n])+)\1"""
    r"""|\bimport\s*\(\s*(['"`])((?:\\.|(?!\3)[^\\\n])+)\3\s*(?:,[^)]*)?\)""",
    re.ASCII,
)
_DYNAMIC_IMPORT_RE = re.compile(r"(?<![.\w$])\bimport\s*\(([^)]*)\)", re.ASCII)
_STATIC_IMPORT_ARG_RE = re.compile(r"""^\s*(?:(['"])((?:\\.|(?!\1)[^\\\n])*)\1|`((?:\\.|[^`\\$])*)`)\s*(?:,[\s\S]*)?\Z""")
_JS_ESCAPE_RE = re.compile(r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|([nrtbfv0\\'\"`]))")
_LINE_COMMENT_RE = re.compile(r"^\s*//.*$", re.MULTILINE)
_BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_JS_TS_RE = re.compile(r"\.(?:m?js|ts)\Z")


def _decode_js_string(raw: str) -> str:
    r"""Decode standard JS string escapes (\uXXXX, \u{...}, \xXX, simple escapes)."""
    simple = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\\": "\\", "'": "'", '"': '"', "`": "`"}

    def _replace(match: re.Match[str]) -> str:
        braced, four, hex2, esc = match.groups()
        if braced is not None:
            cp = int(braced, 16)
            if cp > 0x10FFFF:
                raise ValueError(f"invalid unicode escape \\u{{{braced}}}")
            return chr(cp)
        if four is not None:
            return chr(int(four, 16))
        if hex2 is not None:
            return chr(int(hex2, 16))
        return simple.get(esc, esc)

    return _JS_ESCAPE_RE.sub(_replace, raw)


def _strip_comments(source: str) -> str:
    return _BLOCK_COMMENT_RE.sub("", _LINE_COMMENT_RE.sub("", source))


def dynamic_imports(source: str) -> list[str]:
    """Return any non-literal dynamic `import(...)` arguments in ``source``."""
    code = _strip_comments(source)
    bad: list[str] = []
    for match in _DYNAMIC_IMPORT_RE.finditer(code):
        arg = match.group(1).strip()
        if _STATIC_IMPORT_ARG_RE.match(arg) is None:
            bad.append(arg)
    return bad


def relative_imports(source: str) -> list[str]:
    """The relative paths a module imports, in order (with JS string escapes decoded)."""
    # Strip line comments first: an import in a comment imports nothing.
    code = _strip_comments(source)
    found: list[str] = []
    for match in _IMPORT_RE.finditer(code):
        quote = match.group(1) or match.group(3)
        raw = match.group(2) if match.group(1) is not None else match.group(4)
        assert quote is not None and raw is not None
        if quote == "`" and "${" in raw:
            continue
        decoded = _decode_js_string(raw)
        if decoded.startswith(("./", "../")):
            found.append(decoded)
    return found


def _escapes_root(posix_rel: str) -> bool:
    return posix_rel == ".." or posix_rel.startswith("../") or posix_rel.startswith("/")


def check_recipe_imports(recipes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Return a list of problems (empty when every relative import resolves within installed files).

    ``recipes`` maps each recipe name to ``{'recipes': [dependencies.recipe], 'files': {'<app path>': '<content>'}}``.
    """

    def _installed(name: str) -> set[str]:
        paths: set[str] = set()
        seen: set[str] = set()
        stack = [name]
        while stack:
            current = stack.pop()
            if current in seen or current not in recipes:
                continue
            seen.add(current)
            paths.update(recipes[current]["files"].keys())
            stack.extend(recipes[current]["recipes"])
        return paths

    problems: list[str] = []
    for name, recipe in recipes.items():
        paths = _installed(name)
        for path, content in recipe["files"].items():
            if _JS_TS_RE.search(path) is None:
                continue
            for dyn in dynamic_imports(content):
                problems.append(
                    f"{name}: {path} uses non-literal dynamic import({dyn}): "
                    "use a static relative or package import so dependencies can be verified statically."
                )
            for spec in relative_imports(content):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
                if _escapes_root(target) or target not in paths:
                    problems.append(
                        f'{name}: {path} imports "{spec}" ({target}), which neither {name} nor its recipe '
                        "dependencies install: add the recipe that copies it to dependencies.recipe in its "
                        "manifest.json."
                    )
    return problems


def _validate_copy_subpath(recipe: str, label: str, rel: str) -> str:
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        raise ValueError(f"{recipe}: invalid {label} path in copy-files: {rel!r}")
    normalized = posixpath.normpath(rel)
    if _escapes_root(normalized):
        raise ValueError(f"{recipe}: {label} path escapes recipe root in copy-files: {rel!r}")
    return normalized


def _walk_copy_files_strict(recipe: str, base_dir: Path) -> list[str]:
    """Recursively walk ``base_dir``, rejecting symlinks and skipping dot-prefixed entries."""
    found: list[str] = []

    def _walk(rel_dir: str) -> None:
        abs_dir = base_dir / rel_dir if rel_dir else base_dir
        with os.scandir(abs_dir) as entries:
            for entry in entries:
                rel_path = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
                if entry.is_symlink():
                    raise ValueError(f"{recipe}: symlink is not allowed in copy-files: {rel_path}")
                if entry.name.startswith("."):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    _walk(rel_path)
                elif entry.is_file(follow_symlinks=False):
                    found.append(rel_path)

    _walk("")
    found.sort()
    return found


def _read_copied_file(path: Path, rel_path: str) -> str:
    if _JS_TS_RE.search(rel_path) is not None:
        return read_utf8(path)
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read()


def load_kit(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, dict[str, Any]]:
    """The kit's recipes as ``check_recipe_imports()`` reads them: each file of each ``copy-files`` entry."""
    root_path = Path(root)
    recipes: dict[str, dict[str, Any]] = {}
    for recipe in list_recipes(root_path):
        recipe_root = root_path / recipe
        resolved_recipe_root = recipe_root.resolve()
        manifest = load_strict_json(recipe_root / "manifest.json")
        if not isinstance(manifest, dict):
            raise ValueError(f"{recipe}/manifest.json must be a JSON object")
        copy_files = manifest.get("copy-files") or {}
        if not isinstance(copy_files, dict):
            raise ValueError(f"{recipe}/manifest.json: copy-files must be an object")
        files: dict[str, str] = {}
        for source, destination in copy_files.items():
            norm_source = _validate_copy_subpath(recipe, "source", source)
            norm_destination = _validate_copy_subpath(recipe, "destination", destination)
            current = recipe_root
            for part in Path(norm_source).parts:
                if part == ".":
                    continue
                current = current / part
                if current.is_symlink():
                    raise ValueError(f"{recipe}: symlink is not allowed in copy-files source: {source}")
            if not current.exists():
                continue
            if not current.resolve().is_relative_to(resolved_recipe_root):
                raise ValueError(f"{recipe}: copy-files source escapes recipe directory: {source}")
            if current.is_dir():
                for rel in _walk_copy_files_strict(recipe, current):
                    app_path = posixpath.normpath(posixpath.join(norm_destination, rel))
                    if _escapes_root(app_path):
                        raise ValueError(f"{recipe}: copy-files destination escapes app root: {app_path}")
                    files[app_path] = _read_copied_file(current / rel, rel)
        dependencies = manifest.get("dependencies") or {}
        recipe_deps = dependencies.get("recipe") if isinstance(dependencies, dict) else []
        recipes[recipe] = {"recipes": list(recipe_deps or ()), "files": files}
    return recipes


def main() -> int:
    try:
        kit = load_kit(REPO_ROOT)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    problems = check_recipe_imports(kit)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print("ok: every relative import in the recipes names a file the recipe or its recipe dependencies install")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
