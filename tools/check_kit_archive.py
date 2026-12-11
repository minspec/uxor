#!/usr/bin/env python3
"""Fail-closed allowlist check for the exported Symfony UX Toolkit kit archive (git archive HEAD).

GitHub's release archives (`archive/<version>.zip`) honor `.gitattributes` `export-ignore`
identically to `git archive`. `ux-toolkit-kit-lint` rejects unexpected top-level directories, not
arbitrary root files, stray files inside a recipe, symlinks, or non-regular tar entries. This check
inspects the raw POSIX tar stream from `git archive` and permits only the exact shipped root files
and each recipe's declared metadata (`manifest.json`, `README.md`) plus files matched by its
`manifest.json` `copy-files` sources.

Usage:
  python3 -I -B tools/check_kit_archive.py [--root <dir>] [--revision <rev>]
"""

from collections.abc import Iterable, Mapping
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, loads_strict_json  # noqa: E402

ALLOWED_ROOT_FILES: frozenset[str] = frozenset(
    {
        "INSTALL.md",
        "LICENSE",
        "NOTICE",
        "README.md",
        "icon.svg",
        "kit.css",
        "kit.js",
        "manifest.json",
    }
)

REQUIRED_ROOT_FILES: frozenset[str] = frozenset(ALLOWED_ROOT_FILES)

_SAFE_REVISION_RE = re.compile(r"^[A-Za-z0-9._/@^~-]+\Z")
_ZERO_BLOCK = bytes(512)


def _read_null_terminated(buf: bytes, start: int, length: int) -> str:
    chunk = buf[start : start + length]
    nul = chunk.find(0)
    if nul >= 0:
        chunk = chunk[:nul]
    return chunk.decode("utf-8")


def _parse_octal(buf: bytes, start: int, length: int) -> int:
    raw = _read_null_terminated(buf, start, length).strip()
    if not raw:
        return 0
    try:
        value = int(raw, 8)
    except ValueError as exc:
        raise ValueError(f"Invalid tar octal field: {raw}") from exc
    if value < 0:
        raise ValueError(f"Invalid tar octal field: {raw}")
    return value


def _parse_pax_records(payload: bytes) -> dict[str, str]:
    records: dict[str, str] = {}
    offset = 0
    total = len(payload)
    while offset < total:
        space = payload.find(b" ", offset)
        if space == -1:
            break
        try:
            length = int(payload[offset:space].decode("ascii"), 10)
        except ValueError:
            break
        if length <= 0:
            break
        record = payload[space + 1 : offset + length].rstrip(b"\n").decode("utf-8")
        eq = record.find("=")
        if eq > 0:
            records[record[:eq]] = record[eq + 1 :]
        offset += length
    return records


def parse_tar_entries(buffer: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Parse a POSIX/ustar/PAX tar buffer into entry descriptors without extracting to disk.

    Each entry has ``{"name", "typeflag", "size", "linkname", "content"}``.
    """
    if not isinstance(buffer, (bytes, bytearray, memoryview)):
        raise TypeError("Tar input must be bytes")
    raw = bytes(buffer)
    entries: list[dict[str, Any]] = []
    offset = 0
    total = len(raw)
    next_pax: dict[str, str] | None = None
    next_gnu_long_name: str | None = None
    next_gnu_long_link: str | None = None

    while offset + 512 <= total:
        header = raw[offset : offset + 512]
        offset += 512
        if header == _ZERO_BLOCK:
            break

        name_part = _read_null_terminated(header, 0, 100)
        prefix = _read_null_terminated(header, 345, 155)
        raw_type = header[156]
        typeflag = "0" if raw_type == 0 else chr(raw_type)
        size = _parse_octal(header, 124, 12)
        raw_linkname = _read_null_terminated(header, 157, 100)
        data_end = offset + size
        if data_end > total:
            raise ValueError(f"Truncated tar entry payload for {name_part or '<unnamed>'}")
        payload = raw[offset:data_end]
        padded = ((size + 511) // 512) * 512
        offset += padded

        if typeflag == "g":
            # Global PAX header (e.g. git archive commit comment): metadata only.
            continue
        if typeflag == "x":
            next_pax = _parse_pax_records(payload)
            continue
        if typeflag == "L":
            next_gnu_long_name = payload.decode("utf-8").rstrip("\0")
            continue
        if typeflag == "K":
            next_gnu_long_link = payload.decode("utf-8").rstrip("\0")
            continue

        name = f"{prefix}/{name_part}" if prefix else name_part
        linkname = raw_linkname
        if next_pax and "path" in next_pax:
            name = next_pax["path"]
        if next_pax and "linkpath" in next_pax:
            linkname = next_pax["linkpath"]
        if next_gnu_long_name is not None:
            name = next_gnu_long_name
        if next_gnu_long_link is not None:
            linkname = next_gnu_long_link
        next_pax = None
        next_gnu_long_name = None
        next_gnu_long_link = None

        entries.append(
            {
                "name": name,
                "typeflag": typeflag,
                "size": size,
                "linkname": linkname,
                "content": payload if typeflag == "0" else None,
            }
        )

    return entries


def verify_kit_archive(entries: Iterable[dict[str, Any]], expected: Mapping[str, Any]) -> dict[str, Any]:
    """Validate parsed tar entries against the strict kit archive allowlist."""
    problems: list[str] = []
    recipes = set(expected["recipes"])
    expected_recipe_files = set(expected["expectedRecipeFiles"])
    allowed_root_files = set(expected.get("allowedRootFiles") or ALLOWED_ROOT_FILES)
    required_root_files = set(expected.get("requiredRootFiles") or REQUIRED_ROOT_FILES)
    exported_files: dict[str, dict[str, Any]] = {}
    exported_dirs: set[str] = set()

    if not recipes:
        problems.append("No recipes found in source tree (expected at least one <recipe>/manifest.json).")

    for entry in entries:
        raw_name = entry.get("name")
        if not isinstance(raw_name, str) or not raw_name:
            problems.append("Archive contains an entry with an empty path.")
            continue
        if "\0" in raw_name or "\\" in raw_name:
            problems.append(f"Unsafe archive path: {raw_name}")
            continue
        if raw_name.startswith("/"):
            problems.append(f"Unsafe absolute archive path: {raw_name}")
            continue

        typeflag = entry.get("typeflag")
        is_dir = typeflag == "5"
        is_file = typeflag == "0"
        trimmed = raw_name[2:] if raw_name.startswith("./") else raw_name
        trimmed = trimmed.rstrip("/")

        if trimmed in ("", "."):
            if not is_dir:
                problems.append(f"Archive root entry is not a directory: {raw_name} (type={typeflag})")
            continue

        parts = trimmed.split("/")
        if any(part in ("", ".", "..") for part in parts):
            problems.append(f"Unsafe traversal or malformed archive path: {raw_name}")
            continue

        if typeflag in ("2", "1"):
            kind = "symlink" if typeflag == "2" else "hardlink"
            problems.append(f"Archive must contain only portable regular files and directories ({kind}): {trimmed}")
            continue
        if not is_file and not is_dir:
            problems.append(f"Archive must contain only regular files and directories (type={typeflag}): {trimmed}")
            continue

        if len(parts) == 1:
            if is_dir:
                if parts[0] not in recipes:
                    problems.append(f"Unexpected top-level directory exported in kit archive: {trimmed}/")
                else:
                    exported_dirs.add(trimmed)
            else:
                if parts[0] not in allowed_root_files:
                    problems.append(f"Unexpected root file exported in kit archive: {trimmed}")
                elif trimmed in exported_files:
                    problems.append(f"Duplicate archive entry: {trimmed}")
                else:
                    exported_files[trimmed] = entry
            continue

        top, second = parts[0], parts[1]
        if top not in recipes:
            problems.append(f"Unexpected non-recipe path exported in kit archive: {trimmed}")
            continue
        if second == "tests":
            problems.append(f"Recipe test path must be export-ignored: {trimmed}")
            continue
        if is_dir:
            exported_dirs.add(trimmed)
            continue
        if trimmed in exported_files:
            problems.append(f"Duplicate archive entry: {trimmed}")
            continue
        if trimmed not in expected_recipe_files:
            problems.append(f"Unexpected file inside recipe directory exported in kit archive: {trimmed}")
            continue
        exported_files[trimmed] = entry

    for required in required_root_files:
        if required not in exported_files:
            problems.append(f"Required root kit file missing from archive: {required}")

    for required in expected_recipe_files:
        if required not in exported_files:
            problems.append(f"Required recipe file missing from archive: {required}")

    for recipe in recipes:
        for required in (f"{recipe}/manifest.json", f"{recipe}/README.md"):
            if required not in exported_files:
                problems.append(f"Required recipe metadata missing from archive: {required}")

    root_manifest = exported_files.get("manifest.json")
    if root_manifest is not None and root_manifest.get("content") is not None:
        try:
            parsed = loads_strict_json(root_manifest["content"].decode("utf-8"))
            if (
                not isinstance(parsed, dict)
                or not isinstance(parsed.get("name"), str)
                or not parsed["name"].strip()
                or not isinstance(parsed.get("homepage"), str)
                or not parsed["homepage"].strip()
            ):
                problems.append('Exported manifest.json must declare non-empty "name" and "homepage" strings.')
        except Exception as exc:
            problems.append(f"Exported manifest.json is not valid JSON: {exc}")

    return {"problems": problems, "fileCount": len(exported_files), "recipeCount": len(recipes)}


def derive_expected_recipe_files(
    recipes: Iterable[str],
    tracked_paths: Iterable[str],
    manifests_by_recipe: Mapping[str, str],
) -> dict[str, Any]:
    """Derive permitted and required recipe files from each recipe's manifest.json copy-files sources."""
    problems: list[str] = []
    expected_recipe_files: set[str] = set()
    recipe_list = list(recipes)
    tracked_by_recipe: dict[str, list[str]] = {recipe: [] for recipe in recipe_list}

    for path in tracked_paths:
        slash = path.find("/")
        if slash <= 0:
            continue
        recipe = path[:slash]
        if recipe in tracked_by_recipe:
            tracked_by_recipe[recipe].append(path[slash + 1 :])

    for recipe in recipe_list:
        expected_recipe_files.add(f"{recipe}/manifest.json")
        expected_recipe_files.add(f"{recipe}/README.md")

        raw_manifest = manifests_by_recipe.get(recipe)
        if not isinstance(raw_manifest, str):
            problems.append(f"Unable to read {recipe}/manifest.json to derive allowed recipe files.")
            continue
        try:
            manifest = loads_strict_json(raw_manifest)
        except Exception as exc:
            problems.append(f"Invalid JSON in {recipe}/manifest.json: {exc}")
            continue
        if not isinstance(manifest, dict) or "copy-files" not in manifest:
            continue
        copy_files = manifest["copy-files"]
        if not isinstance(copy_files, dict):
            problems.append(f'{recipe}/manifest.json "copy-files" must be an object mapping source paths to destinations.')
            continue

        rel_files = tracked_by_recipe.get(recipe, [])
        for source in copy_files:
            if not source or source.startswith("/") or "\\" in source or "\0" in source:
                problems.append(
                    f"{recipe}/manifest.json declares unsafe copy-files source: {json.dumps(source, ensure_ascii=False)}"
                )
                continue
            trimmed = source.rstrip("/")
            segments = trimmed.split("/")
            if any(part in ("", ".", "..") for part in segments) or segments[0] == "tests":
                problems.append(
                    f"{recipe}/manifest.json declares disallowed copy-files source: {json.dumps(source, ensure_ascii=False)}"
                )
                continue

            matched = 0
            for rel in rel_files:
                if rel == "tests" or rel.startswith("tests/"):
                    continue
                matches = rel.startswith(source) if source.endswith("/") else rel == source
                if matches:
                    expected_recipe_files.add(f"{recipe}/{rel}")
                    matched += 1
            if matched == 0:
                problems.append(f'{recipe}/manifest.json copy-files source "{source}" matches no tracked files.')

    return {"expectedRecipeFiles": expected_recipe_files, "problems": problems}


def check_repository_archive(root: str | os.PathLike[str] = REPO_ROOT, revision: str = "HEAD") -> dict[str, Any]:
    """Inspect ``git archive --format=tar <revision>`` in a repository checkout."""
    if not revision or revision.startswith("-") or _SAFE_REVISION_RE.match(revision) is None:
        raise ValueError(f"Unsafe Git revision: {revision}")
    root_str = str(root)

    resolved = subprocess.run(
        ["git", "-C", root_str, "rev-parse", "--verify", f"{revision}^{{commit}}"],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8").strip()

    tracked_raw = subprocess.run(
        ["git", "-C", root_str, "ls-tree", "-r", "-z", "--name-only", resolved],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    tracked = [path for path in tracked_raw.split("\0") if path]

    recipes: set[str] = set()
    for path in tracked:
        parts = path.split("/")
        if len(parts) == 2 and parts[1] == "manifest.json":
            recipes.add(parts[0])

    manifests_by_recipe: dict[str, str] = {}
    if recipes:
        ordered_recipes = sorted(recipes)
        batch_input = "".join(f"{resolved}:{recipe}/manifest.json\n" for recipe in ordered_recipes).encode("utf-8")
        batch_out = subprocess.run(
            ["git", "-C", root_str, "cat-file", "--batch"],
            input=batch_input,
            check=True,
            capture_output=True,
        ).stdout
        offset = 0
        for recipe in ordered_recipes:
            nl = batch_out.find(b"\n", offset)
            if nl < 0:
                break
            header = batch_out[offset:nl].decode("utf-8")
            offset = nl + 1
            parts = header.split(" ")
            if len(parts) < 2 or parts[1] == "missing":
                continue
            try:
                size = int(parts[2], 10)
            except (IndexError, ValueError):
                continue
            if size < 0:
                continue
            manifests_by_recipe[recipe] = batch_out[offset : offset + size].decode("utf-8")
            offset += size + 1  # trailing newline after blob payload

    derived = derive_expected_recipe_files(recipes, tracked, manifests_by_recipe)

    tar_buffer = subprocess.run(
        ["git", "-C", root_str, "archive", "--format=tar", resolved],
        check=True,
        capture_output=True,
    ).stdout
    entries = parse_tar_entries(tar_buffer)
    verified = verify_kit_archive(entries, {"recipes": recipes, "expectedRecipeFiles": derived["expectedRecipeFiles"]})
    return {
        **verified,
        "problems": [*derived["problems"], *verified["problems"]],
    }


def _parse_cli(argv: list[str]) -> tuple[Path, str]:
    root = Path(REPO_ROOT)
    revision = "HEAD"
    i = 0
    while i < len(argv):
        if argv[i] == "--root" and i + 1 < len(argv) and argv[i + 1]:
            root = Path(argv[i + 1]).resolve()
            i += 2
        elif argv[i] == "--revision" and i + 1 < len(argv) and argv[i + 1]:
            revision = argv[i + 1]
            i += 2
        else:
            raise ValueError(f"Unknown or incomplete argument: {argv[i]}")
    return root, revision


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        root, revision = _parse_cli(args)
        result = check_repository_archive(root, revision)
    except Exception as exc:
        print(f"check-kit-archive: {exc}", file=sys.stderr)
        return 1

    if result["problems"]:
        print("Kit archive allowlist check failed:", file=sys.stderr)
        for problem in result["problems"]:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(
        f"Kit archive verified: {result['fileCount']} regular files across {result['recipeCount']} recipes; "
        "no unexpected files, directories or links exported."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
