#!/usr/bin/env python3
"""Fails when repository markdown teaches what the kit exists to prevent.

In every code block of every markdown file (outside test-host/), and in the prose outside inline
code, checks for:
- palette colors: a color utility (`bg-`, `text-`, `border-`, `ring-`, `fill-`...) naming a color
  of Tailwind's palette (`tools/contrast/tailwind-palette.json`) that is not one of the theme's
  roles (`theme/assets/styles/uxor.css`);
- `dark:` color overrides (`dark:bg-...`, `dark:text-...`): roles already switch with the theme;
- inline event handlers (`onclick="..."`, any `on...=` attribute) and `style="..."` attributes.

The recipes' templates (`<recipe>/templates/**/*.twig`) are checked for palette colors too.

Usage:
  python3 -I -B tools/docs_lint.py            # every markdown file and recipe template
  python3 -I -B tools/docs_lint.py a.md b.md  # these files only (a .twig file is read as a template)
"""

import os
from pathlib import Path
import re
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import (  # noqa: E402
    REPO_ROOT,
    list_markdown_files,
    list_recipe_files,
    load_strict_json,
    read_utf8,
)
from tools.lib.markdown import scan_markdown, strip_inline_code  # noqa: E402

_COLOR_DECL_RE = re.compile(r"--color-([\w-]+)\s*:", re.ASCII)
_UTILITIES = (
    r"bg|text|border(?:-[trblxyse])?|ring(?:-offset)?|outline|divide|fill|stroke|"
    r"from|via|to|decoration|accent|caret|shadow|inset-shadow|placeholder"
)


def _build_rules(root: Path) -> tuple[tuple[str, re.Pattern[str]], list[tuple[str, re.Pattern[str]]]]:
    theme_css = read_utf8(root / "theme/assets/styles/uxor.css")
    roles = {match.group(1) for match in _COLOR_DECL_RE.finditer(theme_css)}
    palette_data = load_strict_json(root / "tools/contrast/tailwind-palette.json")
    palette_colors = [re.sub(r"^color-", "", key) for key in palette_data["colors"]]
    # longest first, so `blue-700` is matched before a shorter name could be
    palette = sorted((name for name in palette_colors if name not in roles), key=len, reverse=True)
    palette_alt = "|".join(re.escape(name) for name in palette)

    palette_rule = (
        "palette color, use a theme role",
        re.compile(rf"(?<![\w-])(?:[\w-]+:)*(?:{_UTILITIES})-(?:{palette_alt})(?:/\d+)?(?![\w-])", re.ASCII),
    )
    rules = [
        palette_rule,
        (
            "dark: color override, roles switch with the theme",
            re.compile(rf"(?<![\w-])dark:(?:{_UTILITIES})-", re.ASCII),
        ),
        (
            "inline event handler, use a Stimulus action",
            re.compile(r"""(?<![\w.$-])on[a-zA-Z]{3,}\s*=\s*["'{]""", re.ASCII),
        ),
        (
            "style attribute, use classes",
            re.compile(r"""(?<![\w.$-])style\s*=\s*["'{]""", re.ASCII),
        ),
    ]
    return palette_rule, rules


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(REPO_ROOT)
    palette_rule, rules = _build_rules(root)
    problems: list[str] = []

    def _check(
        file_rel: str,
        line_num: int,
        text: str,
        shown: str | None = None,
        only: list[tuple[str, re.Pattern[str]]] | None = None,
    ) -> None:
        display = text if shown is None else shown
        active_rules = rules if only is None else only
        for label, pattern in active_rules:
            found = list(dict.fromkeys(match.group(0).strip() for match in pattern.finditer(text)))
            if found:
                problems.append(f"{file_rel}:{line_num}: {label} ({', '.join(found)}): {display.strip()[:120]}")

    def _scan(file_rel: str, markdown: str) -> None:
        scan_markdown(
            markdown,
            on_prose_line=lambda line, line_num: _check(file_rel, line_num, strip_inline_code(line), line),
            on_code_block=lambda block: [
                _check(file_rel, block["start_line"] + idx, line_text)
                for idx, line_text in enumerate(block["lines"])
            ],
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
        content = read_utf8(full)
        if file_rel.endswith(".twig"):
            for idx, text in enumerate(content.split("\n")):
                _check(file_rel, idx + 1, text, text, [palette_rule])
        else:
            _scan(file_rel, content)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(
            f"\n{len(problems)} problem(s). Fix the template or the example, or mark a block that shows what not "
            "to do with `do-not` after its language (CONTRIBUTING.md, *Docs*).",
            file=sys.stderr,
        )
        return 1

    templates = sum(1 for file_rel in files if file_rel.endswith(".twig"))
    print(
        f"docs-lint: {len(files) - templates} markdown files teach no palette color, dark: override or inline "
        f"handler or style; {templates} recipe templates use no palette color."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
