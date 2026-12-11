#!/usr/bin/env python3
"""Scaffold a new UXor recipe directory matching repository conventions and static validators.

Usage:
  python3 -I -S -B tools/scaffold-recipe.py <recipe-slug> [options]

Examples:
  python3 -I -S -B tools/scaffold-recipe.py status-pill
  python3 -I -S -B tools/scaffold-recipe.py status-pill --stimulus --category "Basic components"
  python3 -I -S -B tools/scaffold-recipe.py pricing-banner --type=block --php --dry-run
  python3 -I -S -B tools/scaffold-recipe.py marketing-shell --type=layout
"""

import argparse
from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT  # noqa: E402
from tools.lib.scaffold import (  # noqa: E402
    RECIPE_TYPES,
    build_spec,
    format_next_steps,
    plan_recipe_files,
    write_recipe_files,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools/scaffold-recipe.py",
        description=(
            "Create a starter UXor recipe directory (manifest.json, README.md, Twig template, "
            "optional Stimulus controller, optional PHP class, and Playwright test stub)."
        ),
    )
    parser.add_argument(
        "recipe",
        help="Recipe directory name in lower-kebab-case (for example 'status-pill').",
    )
    parser.add_argument(
        "--type",
        dest="recipe_type",
        choices=RECIPE_TYPES,
        default="component",
        help="Recipe kind to scaffold (default: component).",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Override PascalCase Twig component / PHP class name (default: derived from recipe slug).",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Override README '# Title' heading (default: title-cased recipe slug).",
    )
    parser.add_argument(
        "--summary",
        default=None,
        help="Override one-line README summary and docs/RECIPES.md description.",
    )
    parser.add_argument(
        "--category",
        default=None,
        help="Target section heading in docs/RECIPES.md (for example 'Basic components', 'Blocks').",
    )
    parser.add_argument(
        "--stimulus",
        action="store_true",
        help="Include a Stimulus controller stub (assets/controllers/uxor_<snake>_controller.js).",
    )
    parser.add_argument(
        "--php",
        action="store_true",
        help="Include a PHP class stub (src/UXor/<Name>/<Name>.php).",
    )
    parser.add_argument(
        "--no-test",
        action="store_true",
        help="Skip creating the Playwright test stub (<recipe>/tests/<recipe>.spec.ts).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned files and next steps without writing to disk.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow writing into an existing recipe directory.",
    )
    parser.add_argument(
        "--root",
        default=str(REPO_ROOT),
        help="Repository root directory (defaults to this UXor checkout).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        spec = build_spec(
            args.recipe,
            recipe_type=args.recipe_type,
            name=args.name,
            title=args.title,
            summary=args.summary,
            category=args.category,
            stimulus=args.stimulus,
            php=args.php,
            with_test=not args.no_test,
            root=root,
        )
        files = plan_recipe_files(spec, root=root)
        written = write_recipe_files(
            spec,
            files,
            root=root,
            dry_run=args.dry_run,
            force=args.force,
        )
    except (ValueError, FileExistsError, OSError) as exc:
        print(f"scaffold-recipe: {exc}", file=sys.stderr)
        return 1

    print(format_next_steps(spec, written, dry_run=args.dry_run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
