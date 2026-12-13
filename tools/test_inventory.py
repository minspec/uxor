#!/usr/bin/env python3
"""Validate ``config/tests/inventory.json`` against the repository and generate/check ``docs/TEST-INVENTORY.md``.

Fails when ``config/tests/inventory.json`` has invalid schema, when ``docs/TEST-INVENTORY.md`` is
stale, or when the inventory has fallen behind the repository:

- a recipe shipping a Stimulus controller (``<recipe>/assets/controllers/*_controller.js``) has no
  row in the matrix, or a matrix row names a recipe that does not exist;
- a Turbo/dialog recipe marks ``Back``, ``Permanent``, and ``Frame, advance`` all as ``·``, or the
  matrix is missing a required Turbo/dialog column;
- a test the inventory names does not exist: a spec named in a matrix cell or anywhere as
  ``lab.<name>`` (``tests/e2e/<name>.spec.ts``), ``recipe:<name>`` (a spec in ``<name>/tests/``),
  ``shot:<recipe>`` (a recipe), a PHPUnit class (``FooTest``, ``FooTest::testBar``, in
  ``test-host/tests/`` or ``website/tests/``), a spec, test file, or ``tools/`` script. Struck text
  (``~~…~~``) is history and is not read;
- a test the inventory does not name: every ``tests/e2e/*.spec.ts`` must be cited (as
  ``tests/e2e/<name>.spec.ts``, `` `<name>` ``, a ``lab.<name>`` anywhere, a matrix cell, or a name
  in a table's test column) and every PHPUnit class in ``test-host/tests/`` as `` `FooTest` ``;
- a rule of ``FOR-AGENTS.md``'s "Working well" (a bullet's bold lead-in) has no row in
  ``rulesAndTests``, a row names a rule that is gone, or a row names no test and is not marked
  ``advice`` or ``gap``.

It checks names, not what the tests establish: a row's claims stay the reviewer's.

Usage:
  python3 -I -S -B tools/test_inventory.py           # default: --check
  python3 -I -S -B tools/test_inventory.py --check   # validate JSON, repo invariants, and docs/TEST-INVENTORY.md
  python3 -I -S -B tools/test_inventory.py --write   # validate JSON and repo invariants, then write docs/TEST-INVENTORY.md
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.config import TEST_INVENTORY_CONFIG_REL  # noqa: E402
from tools.lib.kit import REPO_ROOT, list_recipes, load_strict_json, read_utf8, walk_files  # noqa: E402

TEST_INVENTORY_DOC_REL = "docs/TEST-INVENTORY.md"
REQUIRED_TURBO_COLUMNS: tuple[str, ...] = ("Back", "Permanent", "Frame, advance")

_TOP_LEVEL_KEYS: frozenset[str] = frozenset(
    {
        "version",
        "description",
        "title",
        "lead",
        "howToRead",
        "whichRecipesAreHere",
        "matrix",
        "pageGuard",
        "perRecipe",
        "testHost",
        "rulesAndTests",
        "trustControls",
        "releaseContracts",
        "knownGaps",
        "oauthIntegration",
    }
)
_GUARANTEE_SECTION_KEYS: tuple[str, ...] = (
    "pageGuard",
    "testHost",
    "trustControls",
    "releaseContracts",
    "oauthIntegration",
)
_SECTION_ID_RE = re.compile(r"^[a-z0-9-]+\Z", re.ASCII)
_TURBO_OR_DIALOG_RE = re.compile(r"turbo:before-cache|uxor-turbo\.js|uxor-dialog\.js|showModal\s*\(")
_STRIKETHROUGH_RE = re.compile(r"~~[^~]*~~")
_SECTION_SPLIT_RE = re.compile(r"^## ", re.MULTILINE)
_PARENS_RE = re.compile(r"\([^)]*\)")
_GAP_ID_RE = re.compile(r"^G\d+\Z", re.ASCII)
_TIER_ID_RE = re.compile(r"^T\d\Z", re.ASCII)
_RECIPE_SPEC_REF_RE = re.compile(r"\brecipe:([a-z0-9-]+)", re.ASCII)
_LAB_SPEC_REF_RE = re.compile(r"(?<![\w.-])(lab\.[a-z0-9]+(?:-[a-z0-9]+)*)", re.ASCII)
_SHOT_REF_RE = re.compile(r"\bshot:([a-z0-9-]+)", re.ASCII)
_PHP_TEST_REF_RE = re.compile(r"`([A-Z]\w*Test)(?:::(test\w+))?`", re.ASCII)
_PATH_REF_RE = re.compile(r"`([\w./-]+(?:\.spec\.ts|Test\.php)|tools/[\w./-]+\.(?:mjs|py|sh))`", re.ASCII)
_RULE_BULLET_RE = re.compile(r"^- \*\*(.+?)\*\*", re.MULTILINE)
_NAMED_TEST_RE = re.compile(
    r"(?<![\w.-])lab\.[a-z0-9]|\b(?:recipe|shot):[a-z0-9]|`[A-Z]\w*Test(?:::test\w+)?`|"
    r"`[\w./-]+(?:\.spec\.ts|Test\.php)`|`tools/[\w./-]+\.(?:mjs|py|sh)`",
    re.ASCII,
)
_ADVICE_OR_GAP_RE = re.compile(r"^(?:advice|gap)\b", re.ASCII)


def _is_regular_file(path: Path) -> bool:
    return path.exists() and not path.is_symlink() and path.is_file()


def _list_regular_files(dir_path: Path, suffix: str) -> list[str]:
    if not dir_path.exists() or dir_path.is_symlink() or not dir_path.is_dir():
        return []
    with os.scandir(dir_path) as entries:
        return sorted(
            entry.name
            for entry in entries
            if entry.is_file(follow_symlinks=False) and entry.name.endswith(suffix)
        )


def _is_single_line_str(value: Any, *, allow_empty: bool = False) -> bool:
    if not isinstance(value, str):
        return False
    if "\n" in value or "\r" in value:
        return False
    if not allow_empty and not value.strip():
        return False
    return True


def _check_exact_keys(
    obj: Mapping[str, Any],
    expected: frozenset[str],
    ctx: str,
    errors: list[str],
) -> bool:
    actual = set(obj.keys())
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    for key in missing:
        errors.append(f'{ctx}: missing required key "{key}"')
    for key in extra:
        errors.append(f'{ctx}: unexpected key "{key}"')
    return not missing and not extra


def _validate_str_list(
    value: Any,
    ctx: str,
    errors: list[str],
    *,
    non_empty: bool = False,
    allow_empty_items: bool = False,
) -> bool:
    if not isinstance(value, list):
        errors.append(f"{ctx}: must be a JSON array")
        return False
    if non_empty and not value:
        errors.append(f"{ctx}: must be a non-empty JSON array")
        return False
    ok = True
    for idx, item in enumerate(value):
        if not _is_single_line_str(item, allow_empty=allow_empty_items):
            kind = "single-line string" if allow_empty_items else "non-empty single-line string"
            errors.append(f"{ctx}[{idx}]: must be a {kind}")
            ok = False
    return ok


def _validate_guarantee_section(
    section: Any,
    ctx: str,
    errors: list[str],
    *,
    require_id: bool = False,
) -> str | None:
    if not isinstance(section, dict):
        errors.append(f"{ctx}: must be a JSON object")
        return None
    expected_keys = frozenset({"heading", "intro", "columns", "rows", "notes"} | ({"id"} if require_id else set()))
    _check_exact_keys(section, expected_keys, ctx, errors)

    sec_id: str | None = None
    if require_id:
        raw_id = section.get("id")
        if not isinstance(raw_id, str) or _SECTION_ID_RE.match(raw_id) is None:
            errors.append(f'{ctx}: invalid id "{raw_id}" (expected kebab-case [a-z0-9-]+)')
        else:
            sec_id = raw_id

    if not _is_single_line_str(section.get("heading")):
        errors.append(f'{ctx}: missing non-empty single-line "heading"')
    _validate_str_list(section.get("intro"), f"{ctx}.intro", errors)
    _validate_str_list(section.get("notes"), f"{ctx}.notes", errors)

    columns = section.get("columns")
    cols_ok = _validate_str_list(columns, f"{ctx}.columns", errors, non_empty=True)
    col_count = 0
    if cols_ok:
        assert isinstance(columns, list)
        col_count = len(columns)
        if col_count not in (3, 4):
            errors.append(f"{ctx}.columns: expected 3 or 4 columns, got {col_count}")
            cols_ok = False
        elif col_count == 4 and columns[0] != "Recipe":
            errors.append(f'{ctx}.columns: 4-column table must use "Recipe" as first column, got "{columns[0]}"')
            cols_ok = False

    rows = section.get("rows")
    if not isinstance(rows, list) or not rows:
        errors.append(f"{ctx}.rows: must be a non-empty JSON array")
        return sec_id

    if not cols_ok:
        return sec_id

    expected_row_keys = (
        frozenset({"recipe", "guarantee", "scope", "coveredBy"})
        if col_count == 4
        else frozenset({"guarantee", "scope", "coveredBy"})
    )
    for idx, row in enumerate(rows):
        row_ctx = f"{ctx}.rows[{idx}]"
        if not isinstance(row, dict):
            errors.append(f"{row_ctx}: must be a JSON object")
            continue
        _check_exact_keys(row, expected_row_keys, row_ctx, errors)
        for req_field in ("guarantee", "coveredBy") + (("recipe",) if col_count == 4 else ()):
            if not _is_single_line_str(row.get(req_field)):
                errors.append(f'{row_ctx}: "{req_field}" must be a non-empty single-line string')
        if not _is_single_line_str(row.get("scope"), allow_empty=True):
            errors.append(f'{row_ctx}: "scope" must be a single-line string')

    return sec_id


def load_test_inventory(repo_root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and parse ``config/tests/inventory.json`` strictly (rejecting symlinks, NaN, and Infinity)."""
    path = Path(repo_root) / TEST_INVENTORY_CONFIG_REL
    if path.is_symlink():
        raise ValueError(f"{TEST_INVENTORY_CONFIG_REL} must not be a symlink.")
    if not path.is_file():
        raise FileNotFoundError(f"{TEST_INVENTORY_CONFIG_REL} does not exist.")
    raw = load_strict_json(path)
    if not isinstance(raw, dict):
        raise ValueError(f"{TEST_INVENTORY_CONFIG_REL} must contain a JSON object.")
    return raw


def validate_inventory_schema(data: Any) -> list[str]:
    """Validate the full schema of ``config/tests/inventory.json`` without touching the filesystem."""
    errors: list[str] = []
    ctx = TEST_INVENTORY_CONFIG_REL
    if not isinstance(data, dict):
        return [f"{ctx}: must contain a JSON object"]

    _check_exact_keys(data, _TOP_LEVEL_KEYS, ctx, errors)

    version = data.get("version")
    if isinstance(version, bool) or version != 1:
        errors.append(f"{ctx}: version must be 1")

    for field in ("description", "title", "lead"):
        if not _is_single_line_str(data.get(field)):
            errors.append(f'{ctx}: "{field}" must be a non-empty single-line string')

    # howToRead
    how = data.get("howToRead")
    if not isinstance(how, dict):
        errors.append(f'{ctx}: "howToRead" must be a JSON object')
    else:
        _check_exact_keys(how, frozenset({"heading", "items"}), f"{ctx}.howToRead", errors)
        if not _is_single_line_str(how.get("heading")):
            errors.append(f'{ctx}.howToRead: "heading" must be a non-empty single-line string')
        items = how.get("items")
        if not isinstance(items, list) or not items:
            errors.append(f'{ctx}.howToRead.items: must be a non-empty JSON array')
        else:
            for idx, item in enumerate(items):
                ictx = f"{ctx}.howToRead.items[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"{ictx}: must be a JSON object")
                    continue
                _check_exact_keys(item, frozenset({"label", "text"}), ictx, errors)
                for field in ("label", "text"):
                    if not _is_single_line_str(item.get(field)):
                        errors.append(f'{ictx}: "{field}" must be a non-empty single-line string')

    # whichRecipesAreHere
    which = data.get("whichRecipesAreHere")
    if not isinstance(which, dict):
        errors.append(f'{ctx}: "whichRecipesAreHere" must be a JSON object')
    else:
        _check_exact_keys(which, frozenset({"heading", "intro", "criteria", "notes"}), f"{ctx}.whichRecipesAreHere", errors)
        for field in ("heading", "intro"):
            if not _is_single_line_str(which.get(field)):
                errors.append(f'{ctx}.whichRecipesAreHere: "{field}" must be a non-empty single-line string')
        criteria = which.get("criteria")
        if not isinstance(criteria, list) or not criteria:
            errors.append(f"{ctx}.whichRecipesAreHere.criteria: must be a non-empty JSON array")
        else:
            for idx, item in enumerate(criteria):
                cctx = f"{ctx}.whichRecipesAreHere.criteria[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"{cctx}: must be a JSON object")
                    continue
                _check_exact_keys(item, frozenset({"label", "text"}), cctx, errors)
                for field in ("label", "text"):
                    if not _is_single_line_str(item.get(field)):
                        errors.append(f'{cctx}: "{field}" must be a non-empty single-line string')
        _validate_str_list(which.get("notes"), f"{ctx}.whichRecipesAreHere.notes", errors)

    # matrix
    matrix = data.get("matrix")
    if not isinstance(matrix, dict):
        errors.append(f'{ctx}: "matrix" must be a JSON object')
    else:
        mctx = f"{ctx}.matrix"
        _check_exact_keys(
            matrix,
            frozenset({"heading", "intro", "recipeColumn", "columns", "rows", "notes"}),
            mctx,
            errors,
        )
        for field in ("heading", "recipeColumn"):
            if not _is_single_line_str(matrix.get(field)):
                errors.append(f'{mctx}: "{field}" must be a non-empty single-line string')
        _validate_str_list(matrix.get("intro"), f"{mctx}.intro", errors)
        _validate_str_list(matrix.get("notes"), f"{mctx}.notes", errors)

        columns = matrix.get("columns")
        col_set: set[str] = set()
        if _validate_str_list(columns, f"{mctx}.columns", errors, non_empty=True):
            assert isinstance(columns, list)
            for col in columns:
                if col in col_set:
                    errors.append(f'{mctx}.columns: duplicate column "{col}"')
                col_set.add(col)
            for req_col in REQUIRED_TURBO_COLUMNS:
                if req_col not in col_set:
                    errors.append(f'{mctx}.columns: missing required column "{req_col}"')

        rows = matrix.get("rows")
        if not isinstance(rows, list) or not rows:
            errors.append(f"{mctx}.rows: must be a non-empty JSON array")
        else:
            seen_recipes: set[str] = set()
            for idx, row in enumerate(rows):
                rctx = f"{mctx}.rows[{idx}]"
                if not isinstance(row, dict):
                    errors.append(f"{rctx}: must be a JSON object")
                    continue
                _check_exact_keys(row, frozenset({"recipes", "cells"}), rctx, errors)
                row_recipes = row.get("recipes")
                if _validate_str_list(row_recipes, f"{rctx}.recipes", errors, non_empty=True):
                    assert isinstance(row_recipes, list)
                    for recipe in row_recipes:
                        if recipe in seen_recipes:
                            errors.append(f'{rctx}.recipes: duplicate recipe "{recipe}" across matrix rows')
                        seen_recipes.add(recipe)
                cells = row.get("cells")
                if not isinstance(cells, dict):
                    errors.append(f"{rctx}.cells: must be a JSON object")
                elif col_set:
                    cell_keys = set(cells.keys())
                    for missing_col in sorted(col_set - cell_keys):
                        errors.append(f'{rctx}.cells: missing column "{missing_col}"')
                    for extra_col in sorted(cell_keys - col_set):
                        errors.append(f'{rctx}.cells: unexpected column "{extra_col}"')
                    for col, val in cells.items():
                        if not _is_single_line_str(val):
                            errors.append(f'{rctx}.cells["{col}"]: must be a non-empty single-line string')

    # Standard guarantee-table sections
    for sec_key in _GUARANTEE_SECTION_KEYS:
        _validate_guarantee_section(data.get(sec_key), f"{ctx}.{sec_key}", errors)

    # perRecipe
    per_recipe = data.get("perRecipe")
    if not isinstance(per_recipe, dict):
        errors.append(f'{ctx}: "perRecipe" must be a JSON object')
    else:
        pctx = f"{ctx}.perRecipe"
        _check_exact_keys(per_recipe, frozenset({"heading", "intro", "sections"}), pctx, errors)
        if not _is_single_line_str(per_recipe.get("heading")):
            errors.append(f'{pctx}: "heading" must be a non-empty single-line string')
        _validate_str_list(per_recipe.get("intro"), f"{pctx}.intro", errors)
        sections = per_recipe.get("sections")
        if not isinstance(sections, list) or not sections:
            errors.append(f"{pctx}.sections: must be a non-empty JSON array")
        else:
            seen_ids: set[str] = set()
            for idx, sec in enumerate(sections):
                sec_id = _validate_guarantee_section(sec, f"{pctx}.sections[{idx}]", errors, require_id=True)
                if sec_id is not None:
                    if sec_id in seen_ids:
                        errors.append(f'{pctx}.sections[{idx}]: duplicate id "{sec_id}"')
                    seen_ids.add(sec_id)

    # rulesAndTests
    rules_sec = data.get("rulesAndTests")
    if not isinstance(rules_sec, dict):
        errors.append(f'{ctx}: "rulesAndTests" must be a JSON object')
    else:
        rctx = f"{ctx}.rulesAndTests"
        _check_exact_keys(rules_sec, frozenset({"heading", "intro", "columns", "rows"}), rctx, errors)
        if not _is_single_line_str(rules_sec.get("heading")):
            errors.append(f'{rctx}: "heading" must be a non-empty single-line string')
        _validate_str_list(rules_sec.get("intro"), f"{rctx}.intro", errors)
        r_cols = rules_sec.get("columns")
        if _validate_str_list(r_cols, f"{rctx}.columns", errors, non_empty=True):
            assert isinstance(r_cols, list)
            if len(r_cols) != 3:
                errors.append(f"{rctx}.columns: expected 3 columns, got {len(r_cols)}")
        r_rows = rules_sec.get("rows")
        if not isinstance(r_rows, list) or not r_rows:
            errors.append(f"{rctx}.rows: must be a non-empty JSON array")
        else:
            for idx, row in enumerate(r_rows):
                row_ctx = f"{rctx}.rows[{idx}]"
                if not isinstance(row, dict):
                    errors.append(f"{row_ctx}: must be a JSON object")
                    continue
                _check_exact_keys(row, frozenset({"rule", "tests", "establishes"}), row_ctx, errors)
                for field in ("rule", "tests", "establishes"):
                    if not _is_single_line_str(row.get(field)):
                        errors.append(f'{row_ctx}: "{field}" must be a non-empty single-line string')

    # knownGaps
    gaps_sec = data.get("knownGaps")
    if not isinstance(gaps_sec, dict):
        errors.append(f'{ctx}: "knownGaps" must be a JSON object')
    else:
        gctx = f"{ctx}.knownGaps"
        _check_exact_keys(gaps_sec, frozenset({"heading", "columns", "rows", "notes"}), gctx, errors)
        if not _is_single_line_str(gaps_sec.get("heading")):
            errors.append(f'{gctx}: "heading" must be a non-empty single-line string')
        g_cols = gaps_sec.get("columns")
        if _validate_str_list(g_cols, f"{gctx}.columns", errors, non_empty=True, allow_empty_items=True):
            assert isinstance(g_cols, list)
            if len(g_cols) != 3:
                errors.append(f"{gctx}.columns: expected 3 columns, got {len(g_cols)}")
            else:
                if not g_cols[1].strip() or not g_cols[2].strip():
                    errors.append(f"{gctx}.columns: columns 2 and 3 must be non-empty")
        g_rows = gaps_sec.get("rows")
        if not isinstance(g_rows, list):
            errors.append(f"{gctx}.rows: must be a JSON array")
        else:
            seen_gaps: set[str] = set()
            for idx, row in enumerate(g_rows):
                row_ctx = f"{gctx}.rows[{idx}]"
                if not isinstance(row, dict):
                    errors.append(f"{row_ctx}: must be a JSON object")
                    continue
                _check_exact_keys(row, frozenset({"id", "gap", "proposedCoverage"}), row_ctx, errors)
                gap_id = row.get("id")
                if not isinstance(gap_id, str) or _GAP_ID_RE.match(gap_id) is None:
                    errors.append(f'{row_ctx}: invalid gap id "{gap_id}" (expected G<number>)')
                elif gap_id in seen_gaps:
                    errors.append(f'{row_ctx}: duplicate gap id "{gap_id}"')
                else:
                    seen_gaps.add(gap_id)
                for field in ("gap", "proposedCoverage"):
                    if not _is_single_line_str(row.get(field)):
                        errors.append(f'{row_ctx}: "{field}" must be a non-empty single-line string')
        _validate_str_list(gaps_sec.get("notes"), f"{gctx}.notes", errors)

    return errors


def check_turbo_dialog_matrix_rows(
    matrix: Mapping[str, Any],
    controller_sources_by_recipe: Mapping[str, str],
) -> list[str]:
    """Verify every recipe using Turbo cache or native ``<dialog>`` lifecycle does not mark Back,
    Permanent, and Frame, advance all as ``·``, validating directly from structured JSON.
    """
    columns = matrix.get("columns")
    rows = matrix.get("rows")
    errors: list[str] = []
    if not isinstance(columns, list) or not all(isinstance(col, str) for col in columns):
        return [f"{TEST_INVENTORY_CONFIG_REL}: matrix is missing a valid columns array"]
    column_set = set(columns)
    for column in REQUIRED_TURBO_COLUMNS:
        if column not in column_set:
            errors.append(f'{TEST_INVENTORY_CONFIG_REL}: matrix is missing required column "{column}"')
    if errors:
        return errors

    if not isinstance(rows, list):
        return [f"{TEST_INVENTORY_CONFIG_REL}: matrix is missing a valid rows array"]

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        row_recipes = row.get("recipes")
        cells = row.get("cells")
        if not isinstance(row_recipes, list) or not isinstance(cells, Mapping):
            continue
        for recipe in row_recipes:
            if not isinstance(recipe, str):
                continue
            sources = controller_sources_by_recipe.get(recipe)
            if not sources:
                continue
            if _TURBO_OR_DIALOG_RE.search(sources) is None:
                continue
            back_cell = cells.get("Back", "·")
            permanent_cell = cells.get("Permanent", "·")
            frame_advance_cell = cells.get("Frame, advance", "·")
            if back_cell == "·" and permanent_cell == "·" and frame_advance_cell == "·":
                errors.append(
                    f"{TEST_INVENTORY_CONFIG_REL}: {recipe} uses Turbo cache or <dialog> lifecycle and cannot "
                    'mark Back, Permanent, and Frame, advance all as "·"'
                )
    return errors


def _escape_table_cell(value: str) -> str:
    return value.replace("|", r"\|")


def _render_table_row(cells: Sequence[str]) -> str:
    return "|" + "|".join(f" {_escape_table_cell(cell)} " if cell else " " for cell in cells) + "|"


def _render_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = [
        _render_table_row(headers),
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        out.append(_render_table_row(row))
    return out


def _render_guarantee_section_lines(section: Mapping[str, Any], *, level: int) -> list[str]:
    prefix = "#" * level
    lines: list[str] = [f"{prefix} {section['heading']}", ""]
    for para in section["intro"]:
        lines.extend([para, ""])
    headers: list[str] = list(section["columns"])
    has_recipe_col = len(headers) == 4
    table_rows = [
        (
            [row["recipe"], row["guarantee"], row["scope"], row["coveredBy"]]
            if has_recipe_col
            else [row["guarantee"], row["scope"], row["coveredBy"]]
        )
        for row in section["rows"]
    ]
    lines.extend(_render_table(headers, table_rows))
    for note in section["notes"]:
        lines.extend(["", note])
    return lines


def render_test_inventory_markdown(data: Mapping[str, Any]) -> str:
    """Render ``docs/TEST-INVENTORY.md`` deterministically from ``config/tests/inventory.json``."""
    lines: list[str] = [
        f"<!-- Generated from {TEST_INVENTORY_CONFIG_REL} by `python3 -I -S -B tools/test_inventory.py --write`. Do not edit by hand. -->",
        f"# {data['title']}",
        "",
        f"_{data['lead']}_",
        "",
        (
            f"- **Sole source:** [`{TEST_INVENTORY_CONFIG_REL}`](../{TEST_INVENTORY_CONFIG_REL}) — "
            "edit the JSON and run `python3 -I -S -B tools/test_inventory.py --write` to regenerate this document."
        ),
        "",
    ]

    # How to read it
    how = data["howToRead"]
    lines.extend([f"## {how['heading']}", ""])
    for item in how["items"]:
        lines.append(f"- **{item['label']}** {item['text']}")
    lines.append("")

    # Which recipes are here
    which = data["whichRecipesAreHere"]
    lines.extend([f"## {which['heading']}", "", which["intro"], ""])
    for idx, crit in enumerate(which["criteria"], 1):
        lines.append(f"{idx}. **{crit['label']}** {crit['text']}")
    for note in which["notes"]:
        lines.extend(["", note])
    lines.append("")

    # The matrix
    matrix = data["matrix"]
    lines.extend([f"## {matrix['heading']}", ""])
    for para in matrix["intro"]:
        lines.extend([para, ""])
    matrix_headers = [matrix["recipeColumn"], *matrix["columns"]]
    matrix_rows = [
        [", ".join(row["recipes"]), *(row["cells"][col] for col in matrix["columns"])]
        for row in matrix["rows"]
    ]
    lines.extend(_render_table(matrix_headers, matrix_rows))
    for note in matrix["notes"]:
        lines.extend(["", note])
    lines.append("")

    # The page guard
    lines.extend(_render_guarantee_section_lines(data["pageGuard"], level=2))
    lines.append("")

    # Per recipe
    per_recipe = data["perRecipe"]
    lines.extend([f"## {per_recipe['heading']}", ""])
    for para in per_recipe["intro"]:
        lines.extend([para, ""])
    for idx, sec in enumerate(per_recipe["sections"]):
        if idx > 0:
            lines.append("")
        lines.extend(_render_guarantee_section_lines(sec, level=3))
    lines.append("")

    # The test host, its lab and its static export
    lines.extend(_render_guarantee_section_lines(data["testHost"], level=2))
    lines.append("")

    # Rules and their tests
    rules_sec = data["rulesAndTests"]
    lines.extend([f"## {rules_sec['heading']}", ""])
    for para in rules_sec["intro"]:
        lines.extend([para, ""])
    lines.extend(
        _render_table(
            rules_sec["columns"],
            [[row["rule"], row["tests"], row["establishes"]] for row in rules_sec["rows"]],
        )
    )
    lines.append("")

    # Repository and agent trust controls
    lines.extend(_render_guarantee_section_lines(data["trustControls"], level=2))
    lines.append("")

    # Release workflow contracts
    lines.extend(_render_guarantee_section_lines(data["releaseContracts"], level=2))
    lines.append("")

    # Known gaps
    gaps_sec = data["knownGaps"]
    lines.extend([f"## {gaps_sec['heading']}", ""])
    lines.extend(
        _render_table(
            gaps_sec["columns"],
            [[row["id"], row["gap"], row["proposedCoverage"]] for row in gaps_sec["rows"]],
        )
    )
    for note in gaps_sec["notes"]:
        lines.extend(["", note])
    lines.append("")

    # OAuth authentication integration
    lines.extend(_render_guarantee_section_lines(data["oauthIntegration"], level=2))
    lines.append("")

    return "\n".join(lines)


def write_test_inventory_markdown(
    data: Mapping[str, Any],
    repo_root: str | os.PathLike[str] = REPO_ROOT,
) -> None:
    """Atomically write ``docs/TEST-INVENTORY.md`` rendered from ``data``."""
    doc_path = Path(repo_root) / TEST_INVENTORY_DOC_REL
    if doc_path.is_symlink():
        raise ValueError(f"{TEST_INVENTORY_DOC_REL} must not be a symlink.")
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_test_inventory_markdown(data)

    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=doc_path.parent,
            prefix=".TEST-INVENTORY.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_name = fh.name
            fh.write(rendered)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, doc_path)
    except Exception:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise


def _iter_guarantee_section_strings(section: Mapping[str, Any]) -> Iterator[str]:
    yield section["heading"]
    yield from section["intro"]
    yield from section["columns"]
    for row in section["rows"]:
        if "recipe" in row:
            yield row["recipe"]
        yield row["guarantee"]
        if row["scope"]:
            yield row["scope"]
        yield row["coveredBy"]
    yield from section["notes"]


def _iter_content_strings(data: Mapping[str, Any]) -> Iterator[str]:
    """Yield every human-readable content string from the inventory JSON (excluding schema metadata)."""
    yield data["title"]
    yield data["lead"]

    how = data["howToRead"]
    yield how["heading"]
    for item in how["items"]:
        yield item["label"]
        yield item["text"]

    which = data["whichRecipesAreHere"]
    yield which["heading"]
    yield which["intro"]
    for crit in which["criteria"]:
        yield crit["label"]
        yield crit["text"]
    yield from which["notes"]

    matrix = data["matrix"]
    yield matrix["heading"]
    yield from matrix["intro"]
    yield matrix["recipeColumn"]
    yield from matrix["columns"]
    for row in matrix["rows"]:
        yield ", ".join(row["recipes"])
        for col in matrix["columns"]:
            yield row["cells"][col]
    yield from matrix["notes"]

    yield from _iter_guarantee_section_strings(data["pageGuard"])

    per_recipe = data["perRecipe"]
    yield per_recipe["heading"]
    yield from per_recipe["intro"]
    for sec in per_recipe["sections"]:
        yield from _iter_guarantee_section_strings(sec)

    yield from _iter_guarantee_section_strings(data["testHost"])

    rules_sec = data["rulesAndTests"]
    yield rules_sec["heading"]
    yield from rules_sec["intro"]
    yield from rules_sec["columns"]
    for row in rules_sec["rows"]:
        yield row["rule"]
        yield row["tests"]
        yield row["establishes"]

    yield from _iter_guarantee_section_strings(data["trustControls"])
    yield from _iter_guarantee_section_strings(data["releaseContracts"])

    gaps_sec = data["knownGaps"]
    yield gaps_sec["heading"]
    yield from gaps_sec["columns"]
    for row in gaps_sec["rows"]:
        yield row["id"]
        yield row["gap"]
        yield row["proposedCoverage"]
    yield from gaps_sec["notes"]

    yield from _iter_guarantee_section_strings(data["oauthIntegration"])


def _iter_test_column_strings(data: Mapping[str, Any]) -> Iterator[str]:
    """Yield every test-citation cell directly from structured JSON (matrix cells, Covered by, rule Tests)."""
    matrix = data["matrix"]
    for row in matrix["rows"]:
        for col in matrix["columns"]:
            yield row["cells"][col]

    for sec_key in _GUARANTEE_SECTION_KEYS:
        for row in data[sec_key]["rows"]:
            yield row["coveredBy"]

    for sec in data["perRecipe"]["sections"]:
        for row in sec["rows"]:
            yield row["coveredBy"]

    for row in data["rulesAndTests"]["rows"]:
        yield row["tests"]


def validate_test_inventory(
    repo_root: str | os.PathLike[str] = REPO_ROOT,
    *,
    check_markdown: bool = True,
) -> dict[str, Any]:
    """Validate ``config/tests/inventory.json`` against recipes, specs, PHPUnit tests, ``FOR-AGENTS.md``,
    and (when ``check_markdown`` is True) ``docs/TEST-INVENTORY.md`` freshness.
    """
    root_path = Path(repo_root)
    errors: list[str] = []

    try:
        data = load_test_inventory(root_path)
    except (OSError, ValueError) as exc:
        return {"errors": [str(exc)], "summary": ""}

    schema_errors = validate_inventory_schema(data)
    if schema_errors:
        return {"errors": list(dict.fromkeys(schema_errors)), "summary": ""}

    def _read(rel: str) -> str:
        return read_utf8(root_path / rel)

    def _markdown_section(markdown: str, file_name: str, heading: str) -> str:
        for chunk in _SECTION_SPLIT_RE.split(markdown):
            if chunk.startswith(heading):
                return chunk
        errors.append(f'{file_name}: no "## {heading}" section')
        return ""

    recipes = list_recipes(root_path)
    recipe_set = set(recipes)
    matrix = data["matrix"]
    matrix_rows: list[dict[str, Any]] = matrix["rows"]
    matrix_columns: list[str] = matrix["columns"]

    # 1. Every recipe in the matrix exists, and every recipe shipping a Stimulus controller has a row.
    row_recipe_set: set[str] = set()
    for row in matrix_rows:
        for recipe in row["recipes"]:
            row_recipe_set.add(recipe)
            if recipe not in recipe_set:
                errors.append(
                    f'{TEST_INVENTORY_CONFIG_REL}: matrix row names "{recipe}", which is not a recipe'
                )

    controller_sources_by_recipe: dict[str, str] = {}
    for recipe in recipes:
        controllers = root_path / recipe / "assets" / "controllers"
        files = _list_regular_files(controllers, "_controller.js")
        if files:
            controller_sources_by_recipe[recipe] = "\n".join(read_utf8(controllers / name) for name in files)
            if recipe not in row_recipe_set:
                errors.append(
                    f"{TEST_INVENTORY_CONFIG_REL}: {recipe} ships a Stimulus controller and has no row in the matrix"
                )

    # 2. Every test named in the matrix exists, every G<n> gap names the recipe it covers,
    #    and Turbo/dialog controllers cannot use all `·`.
    gap_rows = {
        row["id"]: f"{row['gap']} {row['proposedCoverage']}"
        for row in data["knownGaps"]["rows"]
    }

    def _check_spec(name: str, where: str) -> None:
        if not _is_regular_file(root_path / "tests/e2e" / f"{name}.spec.ts"):
            errors.append(
                f"{TEST_INVENTORY_CONFIG_REL}: {where} names {name}, and tests/e2e/{name}.spec.ts does not exist"
            )

    for row in matrix_rows:
        row_recipes = row["recipes"]
        first = ", ".join(row_recipes)
        cells = row["cells"]
        for col in matrix_columns:
            cell = _STRIKETHROUGH_RE.sub("", cells[col])
            for name in (part.strip() for part in _PARENS_RE.sub("", cell).split(",")):
                if _GAP_ID_RE.match(name) is not None:
                    gap_text = gap_rows.get(name)
                    if gap_text is None:
                        errors.append(
                            f'{TEST_INVENTORY_CONFIG_REL}: the matrix row {first} cites {name}, which has no row in "knownGaps"'
                        )
                    else:
                        for recipe in row_recipes:
                            if re.search(rf"(?<![\w-]){re.escape(recipe)}(?![\w-])", gap_text, re.ASCII) is None:
                                errors.append(
                                    f"{TEST_INVENTORY_CONFIG_REL}: the matrix row {first} cites {name}, "
                                    f'but "knownGaps" ({name}) does not name {recipe}'
                                )
                elif name not in ("", "·", "css") and _TIER_ID_RE.match(name) is None:
                    _check_spec(name, f"the matrix row {first}")

    errors.extend(check_turbo_dialog_matrix_rows(matrix, controller_sources_by_recipe))

    # Extract all structured content text (with strikethrough removed) for reference validation.
    inventory_text = _STRIKETHROUGH_RE.sub("", "\n".join(_iter_content_strings(data)))

    # Every recipe shipping `<recipe>/tests/*.spec.ts` must be cited via `recipe:<recipe>`.
    cited_recipe_specs = {match.group(1) for match in _RECIPE_SPEC_REF_RE.finditer(inventory_text)}
    for recipe in recipes:
        if _list_regular_files(root_path / recipe / "tests", ".spec.ts") and recipe not in cited_recipe_specs:
            errors.append(
                f"{TEST_INVENTORY_CONFIG_REL}: {recipe}/tests/*.spec.ts exists but recipe:{recipe} is cited nowhere"
            )

    for match in _LAB_SPEC_REF_RE.finditer(inventory_text):
        _check_spec(match.group(1), "the inventory")

    for match in _RECIPE_SPEC_REF_RE.finditer(inventory_text):
        name = match.group(1)
        if not _list_regular_files(root_path / name / "tests", ".spec.ts"):
            errors.append(f"{TEST_INVENTORY_CONFIG_REL}: recipe:{name} names no spec ({name}/tests/*.spec.ts)")

    for match in _SHOT_REF_RE.finditer(inventory_text):
        name = match.group(1)
        if name not in recipe_set:
            errors.append(f"{TEST_INVENTORY_CONFIG_REL}: shot:{name} names no recipe")

    php_tests: dict[str, str] = {}
    test_host_php_tests: list[str] = []
    for rel_path in [
        *walk_files(root_path, "test-host/tests", lambda path, _name: path.endswith("Test.php")),
        *walk_files(root_path, "website/tests", lambda path, _name: path.endswith("Test.php")),
    ]:
        class_name = rel_path.rsplit("/", 1)[-1][:-4]
        php_tests[class_name] = _read(rel_path)
        if rel_path.startswith("test-host/"):
            test_host_php_tests.append(rel_path)

    cited_php_tests: set[str] = set()
    for match in _PHP_TEST_REF_RE.finditer(inventory_text):
        test_name, method = match.group(1), match.group(2)
        cited_php_tests.add(test_name)
        source = php_tests.get(test_name)
        if source is None:
            errors.append(
                f"{TEST_INVENTORY_CONFIG_REL}: {test_name} is not a test class in test-host/tests/ or website/tests/"
            )
        elif method is not None and re.search(rf"function {re.escape(method)}\(", source) is None:
            errors.append(f"{TEST_INVENTORY_CONFIG_REL}: {test_name} has no {method}()")

    for match in _PATH_REF_RE.finditer(inventory_text):
        cited_path = match.group(1)
        if not _is_regular_file(root_path / cited_path):
            errors.append(f"{TEST_INVENTORY_CONFIG_REL}: {cited_path} does not exist")

    # 3. Every browser spec and every test-host PHPUnit class is cited.
    tests_columns = _STRIKETHROUGH_RE.sub("", "\n".join(_iter_test_column_strings(data)))
    spec_files = _list_regular_files(root_path / "tests/e2e", ".spec.ts")
    for file_name in spec_files:
        stem = file_name[: -len(".spec.ts")]
        escaped = re.escape(stem)
        cited = (
            re.search(rf"tests/e2e/{escaped}\.spec\.ts|`{escaped}`", inventory_text, re.ASCII) is not None
            or (
                file_name.startswith("lab.")
                and re.search(rf"(?<![\w.-]){escaped}(?![\w-])", inventory_text, re.ASCII) is not None
            )
            or re.search(rf"(?<![\w./:-]){escaped}(?![\w-]|\.\w)", tests_columns, re.ASCII) is not None
        )
        if not cited:
            errors.append(
                f"{TEST_INVENTORY_CONFIG_REL}: tests/e2e/{file_name} is cited nowhere: add a row naming what it covers"
            )

    for rel_path in sorted(test_host_php_tests):
        test_name = rel_path.rsplit("/", 1)[-1][:-4]
        if test_name not in cited_php_tests:
            errors.append(
                f"{TEST_INVENTORY_CONFIG_REL}: {rel_path} is cited nowhere: add a row naming `{test_name}`"
            )

    # 4. Every rule of FOR-AGENTS.md's "Working well" has a row naming its tests (checked above), or `advice` or `gap`.
    working_well = _markdown_section(_read("FOR-AGENTS.md"), "FOR-AGENTS.md", "Working well")
    rules = [match.group(1) for match in _RULE_BULLET_RE.finditer(working_well)]
    rule_rows: list[dict[str, str]] = data["rulesAndTests"]["rows"]
    for rule in rules:
        count = sum(1 for row in rule_rows if row["rule"] == rule)
        if count == 0:
            errors.append(
                f'FOR-AGENTS.md: the rule "{rule}" has no row in "rulesAndTests" of {TEST_INVENTORY_CONFIG_REL}'
            )
        elif count > 1:
            errors.append(f'{TEST_INVENTORY_CONFIG_REL}: "rulesAndTests" has {count} rows for "{rule}"')

    rule_set = set(rules)
    for row in rule_rows:
        rule = row["rule"]
        tests = _STRIKETHROUGH_RE.sub("", row["tests"])
        if rule not in rule_set:
            errors.append(
                f'{TEST_INVENTORY_CONFIG_REL}: "rulesAndTests" has a row for "{rule}", '
                'which is not a rule of FOR-AGENTS.md\'s "Working well"'
            )
        if _ADVICE_OR_GAP_RE.match(tests) is None and _NAMED_TEST_RE.search(tests) is None:
            errors.append(
                f'{TEST_INVENTORY_CONFIG_REL}: the rule "{rule}" names no test, and is not marked advice or gap'
            )

    # 5. Generated Markdown parity check.
    if check_markdown:
        doc_path = root_path / TEST_INVENTORY_DOC_REL
        rendered = render_test_inventory_markdown(data)
        if not _is_regular_file(doc_path) or read_utf8(doc_path) != rendered:
            errors.append(
                f"{TEST_INVENTORY_DOC_REL} is out of date; run `python3 -I -S -B tools/test_inventory.py --write`."
            )

    return {
        "errors": list(dict.fromkeys(errors)),
        "summary": (
            f"test-inventory: {len(row_recipe_set)} matrix recipes ({len(matrix_rows)} rows), "
            f"{len(rules)} rules, {len(php_tests)} PHPUnit classes checked; "
            f"{len(spec_files)} specs and {len(test_host_php_tests)} test-host PHPUnit classes cited"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    allowed = {"--check", "--write"}
    arg_set = set(raw_args)
    if (
        len(raw_args) != len(arg_set)
        or not arg_set.issubset(allowed)
        or ("--check" in arg_set and "--write" in arg_set)
    ):
        print("Usage: python3 -I -S -B tools/test_inventory.py [--check | --write]", file=sys.stderr)
        return 2

    write_mode = "--write" in arg_set
    result = validate_test_inventory(REPO_ROOT, check_markdown=not write_mode)
    if result["errors"]:
        print("\n".join(result["errors"]), file=sys.stderr)
        return 1

    if write_mode:
        data = load_test_inventory(REPO_ROOT)
        write_test_inventory_markdown(data, REPO_ROOT)
        print(f"Wrote {TEST_INVENTORY_DOC_REL} ({result['summary']}).")
        return 0

    print(result["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
