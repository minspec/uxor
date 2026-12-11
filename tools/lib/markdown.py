"""Shared CommonMark scanning and link/anchor helpers for repository documentation checks."""

from collections.abc import Callable, Mapping
import posixpath
import re
from typing import Any
import unicodedata
import urllib.parse

_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)\Z")
_INLINE_CODE_RE = re.compile(r"(`+)[^`]*?\1")
_MARKDOWN_LANG_RE = re.compile(r"^(?:markdown|md)\Z", re.IGNORECASE)
_ATX_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*\Z")
_INLINE_LINK_RE = re.compile(r"!?\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))")
_EXTERNAL_TARGET_RE = re.compile(r"^(?:[?]|//|[a-z][a-z0-9+.-]*:)", re.IGNORECASE)


def strip_inline_code(line: str) -> str:
    """Strip inline backtick spans (``...``, ````...````) from a single Markdown line."""
    return _INLINE_CODE_RE.sub("", line)


def scan_markdown(
    markdown: str,
    *,
    on_prose_line: Callable[[str, int], None] | None = None,
    on_code_block: Callable[[dict[str, Any]], None] | None = None,
    include_do_not: bool = False,
) -> None:
    """Walk a Markdown document's prose lines and fenced code blocks using CommonMark fence rules.

    ``markdown``/``md`` fences are scanned recursively as nested documents (their nested code blocks
    are visited; their prose is skipped). Fences with ``do-not`` in their info string are skipped
    unless ``include_do_not`` is True.
    """

    def _walk(lines: list[str], offset: int, inner: bool) -> None:
        i = 0
        total = len(lines)
        while i < total:
            line = lines[i]
            open_match = _FENCE_RE.match(line)
            # A backtick fence's info string cannot contain a backtick (CommonMark).
            if open_match is None or (open_match.group(2)[0] == "`" and "`" in open_match.group(3)):
                if not inner and on_prose_line is not None:
                    on_prose_line(line, offset + i + 1)
                i += 1
                continue

            marks = open_match.group(2)
            info = open_match.group(3)
            close_char = "`" if marks[0] == "`" else "~"
            close_re = re.compile(rf"^\s*{re.escape(close_char)}{{{len(marks)},}}\s*\Z")
            end = i + 1
            while end < total and close_re.match(lines[end]) is None:
                end += 1

            body_lines = lines[i + 1 : end]
            words = info.strip().split()
            if words and _MARKDOWN_LANG_RE.match(words[0]) is not None:
                _walk(body_lines, offset + i + 1, True)
            elif include_do_not or "do-not" not in words:
                if on_code_block is not None:
                    on_code_block(
                        {
                            "lines": body_lines,
                            "text": "\n".join(body_lines),
                            "info": info,
                            "words": words,
                            "start_line": offset + i + 2,
                        }
                    )
            i = end + 1

    _walk(markdown.replace("\r\n", "\n").split("\n"), 0, False)


def _strip_angle_bracket_text(text: str) -> str:
    """Drop angle-bracketed tag runs from heading text when computing GitHub anchor slugs."""
    out: list[str] = []
    depth = 0
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">" and depth > 0:
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def _is_slug_char(ch: str) -> bool:
    if ch == "-" or ch.isspace():
        return True
    category = unicodedata.category(ch)
    return category[0] in ("L", "N")


def github_heading_slugs(markdown: str) -> set[str]:
    """GitHub-compatible heading anchor slugs for every ATX heading outside fenced code blocks."""
    counts: dict[str, int] = {}
    slugs: set[str] = set()

    def _on_prose(line: str, _line_number: int) -> None:
        match = _ATX_HEADING_RE.match(line)
        if match is None:
            return
        stripped = re.sub(r"`([^`]*)`", r"\1", match.group(1))
        stripped = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", stripped)
        plain = re.sub(r"[*_~]", "", _strip_angle_bracket_text(stripped)).strip().lower()
        filtered = "".join(ch for ch in plain if _is_slug_char(ch))
        base = re.sub(r"^-+|-+$", "", re.sub(r"\s+", "-", filtered))
        if not base:
            return
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        slugs.add(base if seen == 0 else f"{base}-{seen}")

    scan_markdown(markdown, on_prose_line=_on_prose)
    return slugs


def broken_relative_markdown_links(
    docs_by_path: Mapping[str, str],
    *,
    file_exists: Callable[[str], bool],
    read_file: Callable[[str], str],
) -> list[str]:
    """Find broken relative Markdown links and missing ``#heading`` anchors across repo-relative Markdown files."""
    slug_cache: dict[str, set[str]] = {}

    def _slugs_for(path: str) -> set[str]:
        if path not in slug_cache:
            text = docs_by_path[path] if path in docs_by_path else (read_file(path) if file_exists(path) else "")
            slug_cache[path] = github_heading_slugs(text)
        return slug_cache[path]

    broken: list[str] = []
    for path, raw in docs_by_path.items():
        prose_lines: list[str] = []
        scan_markdown(raw, on_prose_line=lambda line, _num: prose_lines.append(strip_inline_code(line)))
        for match in _INLINE_LINK_RE.finditer("\n".join(prose_lines)):
            target = match.group(1) if match.group(1) is not None else match.group(2)
            if _EXTERNAL_TARGET_RE.match(target) is not None:
                continue
            parts = target.split("#")
            rel_part = parts[0]
            fragment = parts[1] if len(parts) > 1 else None
            clean_rel = urllib.parse.unquote(rel_part.split("?", 1)[0])
            if clean_rel == "":
                destination = path
            else:
                base_dir = posixpath.dirname(path) or "."
                joined = f"{base_dir}/{clean_rel}" if not clean_rel.startswith("/") else clean_rel
                destination = posixpath.normpath(joined).rstrip("/")
                if not destination:
                    destination = "/"
            if (
                destination.startswith("..")
                or destination.startswith("/")
                or (destination not in docs_by_path and not file_exists(destination))
            ):
                broken.append(f"{path} -> {target} (missing target {destination})")
                continue
            if fragment and destination.endswith(".md"):
                decoded_fragment = urllib.parse.unquote(fragment).lower()
                if decoded_fragment not in _slugs_for(destination):
                    broken.append(f"{path} -> {target} (missing anchor #{decoded_fragment} in {destination})")
    return broken
