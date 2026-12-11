#!/usr/bin/env python3
"""Copies of code across the recipes' JavaScript: the same run of tokens (comments and spacing
left out) in two places, in two recipes or twice in one.

Logic the recipes share lives once, in an assets-only recipe's module
(``<recipe>/assets/lib/*.js``: dialog, floating, navigation, turbo) that the others import; a copy
is a second place to change. Two checks, Python stdlib only:

- The duplicated lines of all the recipes' JavaScript stay within ``BUDGET``, the level the kit is
  at: a new copy of ``MIN_TOKENS`` tokens or more raises it and fails. Lower ``BUDGET`` when a
  change removes copies; raise it only for a copy that cannot be shared, saying why in the commit.
- No recipe declares a function or constant under a name a shared module exports
  (``function isPromotedFrameCache`` in a controller): import it instead. Short helpers are below
  ``MIN_TOKENS``, so the first check would not see them.

Usage:
  python3 -I -B tools/js_duplication.py
"""

from collections.abc import Mapping
import os
from pathlib import Path
import re
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, list_recipe_files, read_utf8  # noqa: E402

# The shortest run of tokens that counts as a copy (about four lines of code).
MIN_TOKENS = 40
# The duplicated lines the kit's recipes hold today: the ones listed by `python3 -I -B tools/js_duplication.py`.
BUDGET = 36

# After these tokens a `/` starts a regular expression, after any other a division.
_BEFORE_REGEX: frozenset[str] = frozenset(
    {
        "(",
        ",",
        "=",
        ":",
        "[",
        "!",
        "&",
        "|",
        "?",
        "{",
        "}",
        ";",
        "+",
        "-",
        "*",
        "%",
        "<",
        ">",
        "~",
        "^",
        "=>",
        "&&",
        "||",
        "??",
        "===",
        "!==",
        "==",
        "!=",
        "return",
        "typeof",
        "case",
        "in",
        "of",
        "new",
        "delete",
        "void",
        "throw",
        "else",
        "do",
    }
)
_PUNCTUATORS: tuple[str, ...] = (
    ">>>=",
    "...",
    "===",
    "!==",
    "**=",
    "<<=",
    ">>=",
    ">>>",
    "&&=",
    "||=",
    "??=",
    "=>",
    "==",
    "!=",
    "<=",
    ">=",
    "&&",
    "||",
    "??",
    "?.",
    "++",
    "--",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "&=",
    "|=",
    "^=",
    "**",
    "<<",
    ">>",
)

_WORD_RE = re.compile(r"(?:[A-Za-z_$#][\w$]*|\d[\w.]*)", re.ASCII)
_EXPORT_RE = re.compile(
    r"^export\s+(?:async\s+)?(?:function\*?|const|let|var|class)\s+([\w$]+)",
    re.MULTILINE | re.ASCII,
)
_COMMENT_LINE_RE = re.compile(r"^\s*(?://|\*|/\*)")
_JS_FILE_RE = re.compile(r"\.m?js\Z")
_SHARED_LIB_RE = re.compile(r"^[^/]+/assets/lib/")


def tokenize(source: str) -> list[dict[str, Any]]:
    """The tokens of a module, each ``{'value': str, 'line': int}`` (1-based), without comments and spacing."""
    tokens: list[dict[str, Any]] = []
    line = 1
    i = 0
    length = len(source)

    def _skip_quoted(quote: str) -> int:
        # From the opening quote to the closing one, escapes skipped; a template literal's `${...}` is part of it.
        j = i + 1
        while j < length and source[j] != quote:
            if source[j] == "\\":
                j += 1
            elif quote == "`" and source[j] == "$" and j + 1 < length and source[j + 1] == "{":
                depth = 0
                j += 1
                while j < length:
                    if source[j] == "{":
                        depth += 1
                    elif source[j] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
            j += 1
        return j + 1

    while i < length:
        ch = source[i]
        if ch == "\n":
            line += 1
            i += 1
        elif ch.isspace():
            i += 1
        elif ch == "/" and i + 1 < length and source[i + 1] == "/":
            while i < length and source[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < length and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            stop = length if end == -1 else end + 2
            line += source.count("\n", i, stop)
            i = stop
        elif ch in ('"', "'", "`"):
            end = _skip_quoted(ch)
            text = source[i:end]
            tokens.append({"value": text, "line": line})
            line += text.count("\n")
            i = end
        elif ch == "/" and (not tokens or tokens[-1]["value"] in _BEFORE_REGEX):
            # A regular expression: up to the `/` outside a character class, then its flags.
            j = i + 1
            in_class = False
            while j < length and source[j] != "\n":
                if source[j] == "\\":
                    j += 1
                elif source[j] == "[":
                    in_class = True
                elif source[j] == "]":
                    in_class = False
                elif source[j] == "/" and not in_class:
                    break
                j += 1
            j += 1
            while j < length and source[j].isascii() and source[j].isalpha():
                j += 1
            tokens.append({"value": source[i:j], "line": line})
            i = j
        else:
            word = _WORD_RE.match(source, i, i + 200)
            if word is not None:
                value = word.group(0)
            else:
                value = ch
                for punctuator in _PUNCTUATORS:
                    if source.startswith(punctuator, i):
                        value = punctuator
                        break
            tokens.append({"value": value, "line": line})
            i += len(value)
    return tokens


def find_copies(files: Mapping[str, str], *, min_tokens: int = MIN_TOKENS) -> dict[str, Any]:
    """Find every run of ``min_tokens`` tokens or more appearing in two non-overlapping places.

    Returns ``{'lines': int, 'copies': list[{'file', 'from', 'to', 'also_in'}]}``: the number of
    lines holding a token of a copy (each place counts), and per file the line ranges with the
    other files holding the same code.
    """
    tokenized = [(file_path, tokenize(source)) for file_path, source in files.items()]
    places: dict[tuple[str, ...], list[tuple[str, int]]] = {}
    for file_path, tokens in tokenized:
        values = [tok["value"] for tok in tokens]
        for start in range(0, len(values) - min_tokens + 1):
            key = tuple(values[start : start + min_tokens])
            places.setdefault(key, []).append((file_path, start))

    # Per file, per line: the other files holding a copy that covers it.
    covered: dict[str, dict[int, set[str]]] = {}
    tokens_of = dict(tokenized)
    for occurrences in places.values():
        if len(occurrences) < 2:
            continue
        # Two places that do not overlap: a run repeating itself in a row is not a copy.
        distinct = [
            place
            for idx, place in enumerate(occurrences)
            if any(
                j != idx and (other[0] != place[0] or abs(other[1] - place[1]) >= min_tokens)
                for j, other in enumerate(occurrences)
            )
        ]
        for idx, (place_file, place_start) in enumerate(distinct):
            lines_map = covered.setdefault(place_file, {})
            others = [other_file for j, (other_file, _other_start) in enumerate(distinct) if j != idx]
            for token in tokens_of[place_file][place_start : place_start + min_tokens]:
                also_in = lines_map.setdefault(token["line"], set())
                also_in.update(others)

    total = 0
    copies: list[dict[str, Any]] = []
    for file_path in sorted(covered):
        lines_map = covered[file_path]
        total += len(lines_map)
        # A range goes on over lines without code (a comment, a blank line).
        code_lines = sorted({token["line"] for token in tokens_of[file_path]})
        current_range: dict[str, Any] | None = None
        for line_num in sorted(lines_map):
            if current_range is not None and not any(
                current_range["to"] < other < line_num for other in code_lines
            ):
                current_range["to"] = line_num
                current_range["also_in"].update(lines_map[line_num])
            else:
                current_range = {
                    "file": file_path,
                    "from": line_num,
                    "to": line_num,
                    "also_in": set(lines_map[line_num]),
                }
                copies.append(current_range)

    return {
        "lines": total,
        "copies": [{**copy, "also_in": sorted(copy["also_in"])} for copy in copies],
    }


def exported_names(source: str) -> list[str]:
    """The names a module exports with ``export function``, ``export const``, ``export let`` or ``export class``."""
    return [match.group(1) for match in _EXPORT_RE.finditer(source)]


def find_redeclared(files: Mapping[str, str], shared: Mapping[str, str]) -> list[str]:
    """Find declarations in ``files`` of a name that a shared module exports (in any file except the module itself)."""
    problems: list[str] = []
    for module, source in shared.items():
        for name in exported_names(source):
            declaration = re.compile(
                rf"(?:\bfunction\*?\s+|\b(?:const|let|var|class)\s+){re.escape(name)}\b",
                re.ASCII,
            )
            for file_path, code in files.items():
                if file_path == module:
                    continue
                for idx, text in enumerate(code.split("\n")):
                    if not _COMMENT_LINE_RE.match(text) and declaration.search(text):
                        problems.append(
                            f"{file_path}:{idx + 1} declares {name}, which {module} exports: "
                            "import it from there instead of keeping a copy."
                        )
                        break
    return problems


def load_recipe_scripts(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, dict[str, str]]:
    """The recipes' JavaScript, ``{'<recipe>/assets/...': '<source>'}``, and their shared modules (``assets/lib/``)."""
    root_path = Path(root)
    files: dict[str, str] = {}
    for rel_path in list_recipe_files(root_path, "assets", lambda rel, _name: _JS_FILE_RE.search(rel) is not None):
        files[rel_path] = read_utf8(root_path / rel_path)
    shared = {path: source for path, source in files.items() if _SHARED_LIB_RE.match(path)}
    return {"files": files, "shared": shared}


def check_scripts(
    scripts: Mapping[str, Mapping[str, str]],
    *,
    budget: int = BUDGET,
    min_tokens: int = MIN_TOKENS,
) -> dict[str, Any]:
    """Check duplication budget and shared-name redeclarations on ``scripts`` as ``load_recipe_scripts()`` returns."""
    files = scripts["files"]
    shared = scripts["shared"]
    result = find_copies(files, min_tokens=min_tokens)
    problems = find_redeclared(files, shared)
    if result["lines"] > budget:
        problems.append(
            f"{result['lines']} duplicated lines in the recipes' JavaScript, over the budget of {budget} "
            "(tools/js_duplication.py): move the copy into a shared module (an assets-only recipe, see "
            "floating/README.md) and import it."
        )
    return {"problems": problems, **result}


def check_kit(
    root: str | os.PathLike[str] = REPO_ROOT,
    *,
    budget: int = BUDGET,
    min_tokens: int = MIN_TOKENS,
) -> dict[str, Any]:
    """What is wrong in the kit, a list of messages (empty when it passes), and the copies found."""
    return check_scripts(load_recipe_scripts(root), budget=budget, min_tokens=min_tokens)


def main() -> int:
    result = check_kit(REPO_ROOT)
    for copy in result["copies"]:
        print(f"{copy['file']}:{copy['from']}-{copy['to']} also in {', '.join(copy['also_in'])}")
    print(f"{result['lines']} duplicated lines (runs of {MIN_TOKENS} tokens or more), budget {BUDGET}")
    for problem in result["problems"]:
        print(problem, file=sys.stderr)
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
