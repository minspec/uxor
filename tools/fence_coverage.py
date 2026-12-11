#!/usr/bin/env python3
"""Every README example has a website page, and every recipe has one: a set difference between the
sources and the static site, without a browser.

The sources: each directory holding a manifest.json is a recipe; each block of its README.md
opening at the start of a line with ```` ```<language> {json} ```` is an example
(``{"preview":true}`` shows it rendered), named after the heading above it as
``tools/kit/KitReader.php`` names it: the heading's slug, ``default`` under the title, ``-2``,
``-3``… when a name repeats. A block that looks like an example but that KitReader skips
(indented, JSON that does not parse, ``"preview"`` not ``true``) fails, since its page would
silently be missing.

With ``--site``, check the published website's recipe links and embedded preview URLs against the
README fences, and the runtime export's corresponding light/dark files. A scoped build checks only
its side of that contract.

Usage:
  python3 -I -B tools/fence_coverage.py              # the README examples are well formed
  python3 -I -B tools/fence_coverage.py --site _site # and the saved site has exactly their pages
  python3 -I -B tools/fence_coverage.py --list       # prints <recipe>/<example> for each example
"""

import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, list_recipes, loads_strict_json, read_utf8  # noqa: E402

# AsciiSlugger without a locale (UnicodeString::ascii(), then every run of other characters one "-",
# trimmed, then lowercased). Accents go with NFKD; the Latin letters NFKD keeps whole are mapped as
# ascii() maps them. Any other character outside ASCII would need ICU's transliteration: only the
# punctuation checked to become a "-" is accepted, and anything else (another script, ©, €, ½…) is
# reported instead of guessed.
_LATIN: dict[str, str] = {
    "ß": "ss",
    "ẞ": "SS",
    "Æ": "AE",
    "æ": "ae",
    "Ø": "O",
    "ø": "o",
    "Œ": "OE",
    "œ": "oe",
    "Ł": "L",
    "ł": "l",
    "Đ": "D",
    "đ": "d",
    "Ð": "D",
    "ð": "d",
    "Þ": "TH",
    "þ": "th",
    "ı": "i",
    "Ŀ": "L",
    "ŀ": "l",
    "Ħ": "H",
    "ħ": "h",
    "Ŧ": "T",
    "ŧ": "t",
    "Ŋ": "N",
    "ŋ": "n",
    "ĸ": "q",
    "ƒ": "f",
}
_SEPARATOR_CATEGORIES: frozenset[str] = frozenset({"Zs", "Pd", "Pi", "Pf"})
_EXTRA_SEPARATORS: frozenset[str] = frozenset("…·×→✦✓°§¿«»ʼ")

_PROSE_FENCE_RE = re.compile(r"^```[\s\S]*?^```[ \t]*\r?$", re.MULTILINE)
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+([^\r\n]+)$", re.MULTILINE)
_EXAMPLE_FENCE_RE = re.compile(
    r"^```(\S+)[ \t]+(\{[\s\S]*?\})[ \t]*\r?\n([\s\S]*?)\r?\n```[ \t]*\r?$",
    re.MULTILINE,
)
_ANY_FENCE_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})([^\r\n`]*)\r?$", re.MULTILINE)
_IFRAME_SRC_RE = re.compile(r"""<iframe\b[^>]*?\ssrc=["']([^"']+)["']""", re.IGNORECASE)


def _compact_strict_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def slug(text: str) -> dict[str, str]:
    """Derive a KitReader-compatible ASCII slug or report a non-ASCII character needing ICU."""
    mapped = "".join(_LATIN.get(ch, ch) for ch in text)
    normalized = unicodedata.normalize("NFKD", mapped)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.category(ch).startswith("M"))
    replaced = "".join(
        "-" if (unicodedata.category(ch) in _SEPARATOR_CATEGORIES or ch in _EXTRA_SEPARATORS) else ch
        for ch in ascii_text
    )
    for ch in replaced:
        if ord(ch) > 0x7F:
            return {"error": f'"{ch}"'}
    return {"id": re.sub(r"[^A-Za-z0-9]+", "-", ascii_text).strip("-").lower()}


def base_id(before: str) -> dict[str, str]:
    """KitReader::getExampleBaseId(): last heading above outside code blocks; none or title -> 'default'."""
    prose = _PROSE_FENCE_RE.sub("", before)
    headings = list(_HEADING_RE.finditer(prose))
    if not headings or headings[-1].group(1) == "#":
        return {"id": "default"}
    heading = headings[-1].group(2)
    result = slug(heading)
    if "error" in result:
        return {"error": result["error"], "heading": heading}
    return {"id": result["id"] or "default"}


def _line_of(text: str, index: int) -> int:
    return text[:index].count("\n") + 1


def _list_subdirs(base_dir: Path, rel_path: str) -> list[str]:
    target = base_dir / rel_path
    if not target.exists() or target.is_symlink() or not target.is_dir():
        return []
    with os.scandir(target) as entries:
        return sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False))


def _is_regular_file(path: Path) -> bool:
    return path.exists() and not path.is_symlink() and path.is_file()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(REPO_ROOT)
    problems: list[str] = []

    recipes = list_recipes(root)
    recipe_set = set(recipes)
    examples: dict[str, list[str]] = {}
    embedded: dict[str, list[str]] = {}

    for recipe in recipes:
        rel_path = f"{recipe}/README.md"
        readme_path = root / rel_path
        if not _is_regular_file(readme_path):
            problems.append(f"{recipe}: no README.md, so no recipe page.")
            continue
        doc = read_utf8(readme_path)
        ids: list[str] = []
        previews: list[str] = []
        read_lines: set[int] = set()

        # KitReader::getExamples()
        for match in _EXAMPLE_FENCE_RE.finditer(doc):
            try:
                options = loads_strict_json(match.group(2))
            except ValueError:
                options = None
            if not isinstance(options, dict):
                continue  # reported below, as a block the test host skips
            line_num = _line_of(doc, match.start())
            read_lines.add(line_num)
            derived = base_id(doc[: match.start()])
            if "error" in derived:
                problems.append(
                    f'{rel_path}:{line_num}: can\'t derive the example id of heading "{derived["heading"]}" '
                    f"the way the test host does ({derived['error']} needs ICU's transliteration): "
                    "keep example headings in Latin script."
                )
                continue
            base = derived["id"]
            example_id = base
            suffix = 2
            while example_id in ids:
                example_id = f"{base}-{suffix}"
                suffix += 1
            ids.append(example_id)
            if options.get("preview") is True:
                previews.append(example_id)
            if "preview" in options and options["preview"] is not True:
                problems.append(
                    f'{rel_path}:{line_num}: "preview" is {_compact_strict_json(options["preview"])}: '
                    'write {"preview":true}, or leave the options out for code shown as code only.'
                )

        # Every block whose info string carries options or says preview, as a reader would see it
        for match in _ANY_FENCE_RE.finditer(doc):
            info = match.group(3).strip()
            line_num = _line_of(doc, match.start())
            if ("{" in info or re.search(r"preview", info, re.IGNORECASE)) and line_num not in read_lines:
                problems.append(
                    f'{rel_path}:{line_num}: "{match.group(2)}{info}" is not read as an example '
                    '(KitReader needs ```<language> {"preview":true} at the start of the line, JSON that parses): '
                    "it gets no website page."
                )

        examples[recipe] = ids
        embedded[recipe] = previews

    if "--list" in args:
        for recipe, ids in examples.items():
            for example_id in ids:
                print(f"{recipe}/{example_id}")

    count = sum(len(ids) for ids in examples.values())

    site: str | None = None
    if "--site" in args:
        site_index = args.index("--site")
        if site_index + 1 < len(args):
            site = args[site_index + 1]

    if site:
        site_dir = Path(site).resolve()
        website = "--runtime-only" not in args
        runtime = "--website-only" not in args
        base_path: str | None = None
        for arg in args:
            if arg.startswith("--base-path="):
                base_path = arg[len("--base-path=") :]
                break

        if website:
            index_path = site_dir / "index.html"
            if not _is_regular_file(index_path):
                print(f"{site}: no website index.html. Run tools/build-static.sh first.", file=sys.stderr)
                return 1
            index_html = read_utf8(index_path)
            for recipe in recipes:
                file_path = site_dir / "r" / recipe / "index.html"
                if not _is_regular_file(file_path):
                    problems.append(f"{recipe}: no website page ({file_path}).")
                    continue
                if not re.search(rf"""/r/{re.escape(recipe)}/?["']""", index_html):
                    problems.append(f"{recipe}: the website's index does not link its page.")
                frames = [m.group(1) for m in _IFRAME_SRC_RE.finditer(read_utf8(file_path))]
                for example_id in embedded.get(recipe, []):
                    for theme in ("light", "dark"):
                        expected_path = f"/preview/{recipe}/{example_id}/{theme}/"
                        found = -1
                        for idx, src in enumerate(frames):
                            if src.endswith(expected_path) if base_path is None else src == base_path + expected_path:
                                found = idx
                                break
                        if found < 0:
                            problems.append(f"{file_path}: missing preview iframe for {expected_path}.")
                        else:
                            frames.pop(found)
                for src in frames:
                    if "/preview/" in src:
                        problems.append(f"{file_path}: unexpected preview iframe for {src}.")
            for name in _list_subdirs(site_dir, "r"):
                if name not in recipe_set:
                    problems.append(f'{site}/r/{name}: a website page for "{name}", which has no {name}/manifest.json.')

        if runtime:
            for recipe, ids in examples.items():
                for example_id in ids:
                    for theme in ("light", "dark"):
                        preview_path = site_dir / "preview" / recipe / example_id / theme / "index.html"
                        if not _is_regular_file(preview_path):
                            problems.append(
                                f'{recipe}/README.md, example "{example_id}": no {theme} page '
                                f"({site}/preview/{recipe}/{example_id}/{theme}/index.html)."
                            )
            for recipe in _list_subdirs(site_dir, "preview"):
                known_ids = set(examples.get(recipe, []))
                for example_id in _list_subdirs(site_dir, f"preview/{recipe}"):
                    if example_id not in known_ids:
                        problems.append(
                            f"{site}/preview/{recipe}/{example_id}: a page no example of {recipe}/README.md names "
                            "(its heading's slug differs, or the example is gone)."
                        )

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1

    suffix = f", each with its pages in {site}" if site else ", all read by the test host"
    print(f"fence-coverage: {len(recipes)} recipes, {count} README examples{suffix}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
