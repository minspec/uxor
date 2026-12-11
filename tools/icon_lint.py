#!/usr/bin/env python3
"""Fails when an icon is not from UX Icons' `lucide` set, written in full.

Reads every `<twig:ux:icon>` tag and `ux_icon()` call in the recipes' templates
(`<recipe>/templates/`) and in the markdown (outside test-host/: code blocks, and prose outside
inline code, as tools/docs_lint.py reads it), and checks the name.

Usage:
  python3 -I -B tools/icon_lint.py            # the recipes' templates and every markdown file
  python3 -I -B tools/icon_lint.py a.md b.twig  # these files only
"""

import os
from pathlib import Path
import re
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, list_markdown_files, list_recipe_files, read_utf8  # noqa: E402
from tools.lib.markdown import scan_markdown, strip_inline_code  # noqa: E402

_LUCIDE_RE = re.compile(r"^lucide:[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_LOOKUP_BEFORE_RE = re.compile(r"[\w\])]\s*\Z", re.ASCII)
_KEY_BEFORE_RE = re.compile(r"[{,]\s*\Z")
_KEY_AFTER_RE = re.compile(r"^\s*:")
_COMPARED_BEFORE_RE = re.compile(
    r"(?:[=!<>]=|[<>]|\b(?:in|matches|starts with|ends with|same as\())\s*\Z"
)
_COMPARED_AFTER_RE = re.compile(
    r"^\s*(?:[=!<>]=|[<>]|(?:not\s+)?in\b|matches\b|starts with\b|ends with\b)"
)
_FILTER_RE = re.compile(r"\|\s*(?!default\b)[a-z_]", re.IGNORECASE)
_TAG_OPEN_RE = re.compile(r"<twig:ux:icon\b")
_ATTR_RE = re.compile(r"\s+(:?[\w:.@-]+)(?:\s*=\s*)?", re.ASCII)
_EQUALS_TAIL_RE = re.compile(r"=\s*\Z")
_TWIG_EXPR_RE = re.compile(r"^\{\{-?([\s\S]*?)-?\}\}\Z")
_UX_ICON_CALL_RE = re.compile(r"(?<![\w.])ux_icon\(\s*", re.ASCII)
_WHITESPACE_RE = re.compile(r"\s+")


def _quoted(text: str, at: int) -> tuple[str, int] | None:
    """Return ``(value, end_index)`` for a quoted string at ``text[at]`` (``'`` or ``"``), or None."""
    if at >= len(text):
        return None
    quote = text[at]
    if quote not in ("'", '"'):
        return None
    i = at + 1
    total = len(text)
    while i < total and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return (text[at + 1 : i], i + 1) if i < total else None


def _argument(text: str, at: int) -> str:
    """Return a Twig call's first argument, from ``text[at]`` up to ``,`` or closing delimiter at depth 0."""
    depth = 0
    i = at
    total = len(text)
    while i < total:
        string = _quoted(text, i)
        if string is not None:
            i = string[1]
            continue
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            break
        i += 1
    return text[at:i].strip()


def _strings(expression: str) -> list[str]:
    found: list[str] = []
    i = 0
    total = len(expression)
    while i < total:
        string = _quoted(expression, i)
        if string is not None:
            found.append(string[0])
            i = string[1]
        else:
            i += 1
    return found


def _candidates(expression: str) -> list[str]:
    """Quoted strings of an expression that can be its value (not map keys, lookup keys, or comparisons)."""
    found: list[str] = []
    open_stack: list[dict[str, object]] = []
    i = 0
    total = len(expression)
    while i < total:
        string = _quoted(expression, i)
        if string is None:
            ch = expression[i]
            if ch in "([{":
                open_stack.append({"c": ch, "lookup": ch == "[" and _LOOKUP_BEFORE_RE.search(expression[:i]) is not None})
            elif ch in ")]}":
                if open_stack:
                    open_stack.pop()
            i += 1
            continue
        value, end = string
        before = expression[:i]
        after = expression[end:]
        inside = open_stack[-1] if open_stack else None
        is_key = (
            inside is not None
            and inside["c"] == "{"
            and _KEY_BEFORE_RE.search(before) is not None
            and _KEY_AFTER_RE.match(after) is not None
        )
        is_compared = (
            _COMPARED_BEFORE_RE.search(before) is not None
            or _COMPARED_AFTER_RE.match(after) is not None
        )
        if not is_key and not (inside is not None and inside["lookup"]) and not is_compared:
            found.append(value)
        i = end
    return found


def _unquoted(expression: str) -> str:
    """Expression with its quoted strings emptied, so ``|`` or ``~`` inside one is not read as Twig."""
    out: list[str] = []
    i = 0
    total = len(expression)
    while i < total:
        string = _quoted(expression, i)
        if string is not None:
            out.append("''")
            i = string[1]
        else:
            out.append(expression[i])
            i += 1
    return "".join(out)


def _fault(name: str, expression: bool, text: str) -> str | None:
    if not expression:
        if name == "":
            return "icon without a name"
        return None if _LUCIDE_RE.match(name) is not None else f"icon not a lucide: name written in full ({name})"
    if name == "":
        return "icon without a name"
    stripped = _unquoted(name)
    if "#{" in name or "~" in stripped:
        return f"icon name built from parts, ux:icons:lock misses it ({name})"
    # a filter other than default changes the name ux:icons:lock found
    if _FILTER_RE.search(stripped) is not None:
        return f"icon name changed by a filter, ux:icons:lock misses it ({name})"
    cand = _candidates(name)
    other = [value for value in cand if _LUCIDE_RE.match(value) is None]
    if other:
        return f"icon not a lucide: name written in full ({', '.join(other)})"
    # a variable or a lookup: the names it takes are written in full in the same template or code block
    if any(_LUCIDE_RE.match(value) is not None for value in cand) or any(
        _LUCIDE_RE.match(value) is not None for value in _strings(text)
    ):
        return None
    return f"icon name from a variable, and no lucide: name written in full beside it for ux:icons:lock to find ({name})"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(REPO_ROOT)
    problems: list[str] = []
    expressions: list[str] = []

    def _check(file_rel: str, text: str, line: int) -> None:
        def _at(index: int) -> int:
            return line + text[:index].count("\n")

        def _report(index: int, message: str, shown: str) -> None:
            compact = _WHITESPACE_RE.sub(" ", shown).strip()[:120]
            problems.append(f"{file_rel}:{_at(index)}: {message}: {compact}")

        def _seen(index: int, name: str) -> None:
            expressions.append(f"{file_rel}:{_at(index)}: {name}")

        for tag in _TAG_OPEN_RE.finditer(text):
            i = tag.end()
            name: str | None = None
            expression = False
            while True:
                match = _ATTR_RE.match(text, i)
                if match is None:
                    break
                i = match.end()
                has_eq = (i > 0 and text[i - 1] == "=") or _EQUALS_TAIL_RE.search(match.group(0)) is not None
                value = _quoted(text, i) if has_eq else None
                if value is not None:
                    i = value[1]
                if match.group(1) in ("name", ":name"):
                    name = value[0] if value is not None else ""
                    expression = match.group(1) == ":name"

            gt = text.find(">", i)
            shown_end = gt + 1 if gt >= 0 else i
            shown = text[tag.start() : shown_end]

            if name is not None and not expression and "{{" in name:
                # name="{{ ... }}" is an expression; anything around it builds a name
                inner = _TWIG_EXPR_RE.match(name)
                if inner is not None and "}}" not in inner.group(1):
                    name, expression = inner.group(1).strip(), True
                else:
                    expression = True
                if inner is None:
                    _report(tag.start(), f"icon name built from parts, ux:icons:lock misses it ({name})", shown)
                    continue

            if expression and name is not None and len(name) >= 2:
                lit = _quoted(name, 0)
                if lit is not None and lit[1] == len(name):
                    # :name="'lucide:...'" is a literal
                    name, expression = lit[0], False

            message = _fault("" if name is None else name, expression, text)
            if message is not None:
                _report(tag.start(), message, shown)
            elif expression and name is not None:
                _seen(tag.start(), name)

        for call in _UX_ICON_CALL_RE.finditer(text):
            start = call.end()
            literal = _quoted(text, start)
            arg = _argument(text, start)
            rparen = text.find(")", start + len(arg))
            shown_end = rparen + 1 if rparen >= 0 else start + len(arg)
            shown = text[call.start() : shown_end]
            expression = not (literal is not None and text[start : literal[1]].strip() == arg)
            name = arg if expression else (literal[0] if literal is not None else "")
            message = _fault(name, expression, text)
            if message is not None:
                _report(call.start(), message, shown)
            elif expression:
                _seen(call.start(), name)

    def _scan(file_rel: str, markdown: str) -> None:
        scan_markdown(
            markdown,
            on_prose_line=lambda line_text, line_num: _check(file_rel, strip_inline_code(line_text), line_num),
            on_code_block=lambda block: _check(file_rel, block["text"], block["start_line"]),
        )

    if args:
        files = [os.path.relpath(os.path.abspath(arg), root).replace(os.sep, "/") for arg in args]
    else:
        files = [
            *list_markdown_files(root),
            *list_recipe_files(root, "templates", lambda path, _name: path.endswith(".twig")),
        ]

    for file_rel in sorted(files):
        full = root / file_rel
        if not full.exists():
            continue
        text = read_utf8(full)
        if file_rel.endswith(".md"):
            _scan(file_rel, text)
        else:
            _check(file_rel, text, 1)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(
            f"\n{len(problems)} problem(s). Use a name of UX Icons' lucide set written in full, quoted "
            "(lucide:search), so ux:icons:lock finds it (FOR-AGENTS.md, *Working well*).",
            file=sys.stderr,
        )
        return 1

    print(
        f"icon-lint: {len(files)} templates and markdown files show only lucide: icons written in full; "
        f"{len(expressions)} names are Twig expressions choosing between them:"
    )
    print("\n".join(f"  {line}" for line in expressions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
