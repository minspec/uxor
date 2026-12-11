#!/usr/bin/env python3
"""Fails when ``docs/TEST-INVENTORY.md`` has fallen behind the repository:

- a recipe shipping a Stimulus controller (``<recipe>/assets/controllers/*_controller.js``) has no
  row in the inventory's matrix (its first column, ``sidebar, navbar`` naming two);
- a test the inventory names does not exist: a spec named in a matrix cell or anywhere as
  ``lab.<name>`` (``tests/e2e/<name>.spec.ts``), ``recipe:<name>`` (a spec in ``<name>/tests/``),
  ``shot:<recipe>`` (a recipe), a PHPUnit class (``FooTest``, ``FooTest::testBar``, in
  ``test-host/tests/`` or ``website/tests/``), a spec, test file, or ``tools/`` script. Struck text
  (``~~…~~``) is history and is not read;
- a test the inventory does not name: every ``tests/e2e/*.spec.ts`` must be cited (as
  ``tests/e2e/<name>.spec.ts``, `` `<name>` ``, a ``lab.<name>`` anywhere, a matrix cell, or a name
  in a table row's last cell, its tests column) and every PHPUnit class in ``test-host/tests/`` as
  `` `FooTest` ``;
- a rule of ``FOR-AGENTS.md``'s "Working well" (a bullet's bold lead-in) has no row in the
  inventory's "Rules and their tests" (its first column, the lead-in as written), a row names a
  rule that is gone, or a row names no test and is not marked ``advice`` or ``gap``.

It checks names, not what the tests establish: a row's claims stay the reviewer's.

Usage:
  python3 -I -B tools/test_inventory.py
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

from tools.lib.kit import REPO_ROOT, list_recipes, read_utf8, walk_files  # noqa: E402

REQUIRED_TURBO_COLUMNS: tuple[str, ...] = ("Back", "Permanent", "Frame, advance")

_SEPARATOR_ROW_RE = re.compile(r"^\|[-| ]+\|\Z")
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


def parse_markdown_table(text: str) -> dict[str, Any]:
    """Parse the first Markdown pipe table in ``text``, returning its trimmed header row and data rows."""
    lines = [
        [cell.strip() for cell in line[1:-1].split("|")]
        for line in text.replace("\r\n", "\n").split("\n")
        if line.startswith("|") and _SEPARATOR_ROW_RE.match(line) is None
    ]
    if not lines:
        return {"headers": [], "rows": []}
    return {"headers": lines[0], "rows": lines[1:]}


def check_turbo_dialog_matrix_rows(
    matrix_section_text: str,
    controller_sources_by_recipe: Mapping[str, str],
) -> list[str]:
    """Verify every recipe using Turbo cache or native ``<dialog>`` lifecycle does not mark Back,
    Permanent, and Frame, advance all as ``·``. Column positions come from the matrix header row.
    """
    parsed = parse_markdown_table(matrix_section_text)
    headers: list[str] = parsed["headers"]
    rows: list[list[str]] = parsed["rows"]
    errors: list[str] = []
    value_headers = headers[1:]
    indices: dict[str, int] = {}
    for column in REQUIRED_TURBO_COLUMNS:
        try:
            indices[column] = value_headers.index(column)
        except ValueError:
            errors.append(f'docs/TEST-INVENTORY.md: matrix header is missing required column "{column}"')
    if errors:
        return errors

    for row in rows:
        if not row:
            continue
        first, *cells = row
        row_recipes = [name.strip() for name in first.split(",") if name.strip()]
        for recipe in row_recipes:
            sources = controller_sources_by_recipe.get(recipe)
            if not sources:
                continue
            if _TURBO_OR_DIALOG_RE.search(sources) is None:
                continue
            back_cell = cells[indices["Back"]] if indices["Back"] < len(cells) else "·"
            permanent_cell = cells[indices["Permanent"]] if indices["Permanent"] < len(cells) else "·"
            frame_advance_cell = (
                cells[indices["Frame, advance"]] if indices["Frame, advance"] < len(cells) else "·"
            )
            if back_cell == "·" and permanent_cell == "·" and frame_advance_cell == "·":
                errors.append(
                    f"docs/TEST-INVENTORY.md: {recipe} uses Turbo cache or <dialog> lifecycle and cannot "
                    'mark Back, Permanent, and Frame, advance all as "·"'
                )
    return errors


def _list_regular_files(dir_path: Path, suffix: str) -> list[str]:
    if not dir_path.exists() or dir_path.is_symlink() or not dir_path.is_dir():
        return []
    with os.scandir(dir_path) as entries:
        return sorted(
            entry.name
            for entry in entries
            if entry.is_file(follow_symlinks=False) and entry.name.endswith(suffix)
        )


def _is_regular_file(path: Path) -> bool:
    return path.exists() and not path.is_symlink() and path.is_file()


def validate_test_inventory(repo_root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Validate ``docs/TEST-INVENTORY.md`` against recipes, specs, PHPUnit tests, and ``FOR-AGENTS.md``."""
    root_path = Path(repo_root)
    errors: list[str] = []

    def _read(rel: str) -> str:
        return read_utf8(root_path / rel)

    recipes = list_recipes(root_path)
    recipe_set = set(recipes)
    inventory = _STRIKETHROUGH_RE.sub("", _read("docs/TEST-INVENTORY.md"))

    def _section(markdown: str, file_name: str, heading: str) -> str:
        for chunk in _SECTION_SPLIT_RE.split(markdown):
            if chunk.startswith(heading):
                return chunk
        errors.append(f'{file_name}: no "## {heading}" section')
        return ""

    def _table(text: str) -> list[list[str]]:
        return parse_markdown_table(text)["rows"]

    # The matrix: the table of the "The matrix" section.
    matrix_section = _section(inventory, "docs/TEST-INVENTORY.md", "The matrix")
    matrix = _table(matrix_section)

    # 1. Every recipe with a controller has a row.
    rows = {name.strip() for row in matrix if row for name in row[0].split(",")}
    controller_sources_by_recipe: dict[str, str] = {}
    for recipe in recipes:
        controllers = root_path / recipe / "assets" / "controllers"
        files = _list_regular_files(controllers, "_controller.js")
        if files:
            controller_sources_by_recipe[recipe] = "\n".join(read_utf8(controllers / name) for name in files)
            if recipe not in rows:
                errors.append(
                    f"docs/TEST-INVENTORY.md: {recipe} ships a Stimulus controller and has no row in the matrix"
                )

    # 2. Every test it names exists, every G<n> gap names the recipe it covers, and Turbo/dialog controllers cannot use all `·`.
    gap_rows = {
        row[0]: " ".join(row[1:])
        for row in _table(_section(inventory, "docs/TEST-INVENTORY.md", "Known gaps"))
        if row
    }

    def _check_spec(name: str, where: str) -> None:
        if not _is_regular_file(root_path / "tests/e2e" / f"{name}.spec.ts"):
            errors.append(
                f"docs/TEST-INVENTORY.md: {where} names {name}, and tests/e2e/{name}.spec.ts does not exist"
            )

    for row in matrix:
        if not row:
            continue
        first, *cells = row
        row_recipes = [name.strip() for name in first.split(",") if name.strip()]
        for cell in cells:
            for name in (part.strip() for part in _PARENS_RE.sub("", cell).split(",")):
                if _GAP_ID_RE.match(name) is not None:
                    gap_text = gap_rows.get(name)
                    if gap_text is None:
                        errors.append(
                            f'docs/TEST-INVENTORY.md: the matrix row {first} cites {name}, which has no row in "## Known gaps"'
                        )
                    else:
                        for recipe in row_recipes:
                            if re.search(rf"(?<![\w-]){re.escape(recipe)}(?![\w-])", gap_text, re.ASCII) is None:
                                errors.append(
                                    f"docs/TEST-INVENTORY.md: the matrix row {first} cites {name}, "
                                    f'but "## Known gaps" ({name}) does not name {recipe}'
                                )
                elif name not in ("", "·", "css") and _TIER_ID_RE.match(name) is None:
                    _check_spec(name, f"the matrix row {first}")

    errors.extend(check_turbo_dialog_matrix_rows(matrix_section, controller_sources_by_recipe))

    # Every recipe shipping `<recipe>/tests/*.spec.ts` must be cited via `recipe:<recipe>`.
    cited_recipe_specs = {match.group(1) for match in _RECIPE_SPEC_REF_RE.finditer(inventory)}
    for recipe in recipes:
        if _list_regular_files(root_path / recipe / "tests", ".spec.ts") and recipe not in cited_recipe_specs:
            errors.append(f"docs/TEST-INVENTORY.md: {recipe}/tests/*.spec.ts exists but recipe:{recipe} is cited nowhere")

    for match in _LAB_SPEC_REF_RE.finditer(inventory):
        _check_spec(match.group(1), "the text")

    for match in _RECIPE_SPEC_REF_RE.finditer(inventory):
        name = match.group(1)
        if not _list_regular_files(root_path / name / "tests", ".spec.ts"):
            errors.append(f"docs/TEST-INVENTORY.md: recipe:{name} names no spec ({name}/tests/*.spec.ts)")

    for match in _SHOT_REF_RE.finditer(inventory):
        name = match.group(1)
        if name not in recipe_set:
            errors.append(f"docs/TEST-INVENTORY.md: shot:{name} names no recipe")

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
    for match in _PHP_TEST_REF_RE.finditer(inventory):
        test_name, method = match.group(1), match.group(2)
        cited_php_tests.add(test_name)
        source = php_tests.get(test_name)
        if source is None:
            errors.append(
                f"docs/TEST-INVENTORY.md: {test_name} is not a test class in test-host/tests/ or website/tests/"
            )
        elif method is not None and re.search(rf"function {re.escape(method)}\(", source) is None:
            errors.append(f"docs/TEST-INVENTORY.md: {test_name} has no {method}()")

    for match in _PATH_REF_RE.finditer(inventory):
        cited_path = match.group(1)
        if not _is_regular_file(root_path / cited_path):
            errors.append(f"docs/TEST-INVENTORY.md: {cited_path} does not exist")

    # 3. Every browser spec and every test-host PHPUnit class is cited.
    last_table_cells = [
        line[1:-1].split("|")[-1]
        for line in inventory.replace("\r\n", "\n").split("\n")
        if line.startswith("|") and _SEPARATOR_ROW_RE.match(line) is None
    ]
    tests_columns = "\n".join([*(cell for row in matrix for cell in row[1:]), *last_table_cells])
    spec_files = _list_regular_files(root_path / "tests/e2e", ".spec.ts")
    for file_name in spec_files:
        stem = file_name[: -len(".spec.ts")]
        escaped = re.escape(stem)
        cited = (
            re.search(rf"tests/e2e/{escaped}\.spec\.ts|`{escaped}`", inventory, re.ASCII) is not None
            or (
                file_name.startswith("lab.")
                and re.search(rf"(?<![\w.-]){escaped}(?![\w-])", inventory, re.ASCII) is not None
            )
            or re.search(rf"(?<![\w./:-]){escaped}(?![\w-]|\.\w)", tests_columns, re.ASCII) is not None
        )
        if not cited:
            errors.append(
                f"docs/TEST-INVENTORY.md: tests/e2e/{file_name} is cited nowhere: add a row naming what it covers"
            )

    for rel_path in sorted(test_host_php_tests):
        test_name = rel_path.rsplit("/", 1)[-1][:-4]
        if test_name not in cited_php_tests:
            errors.append(f"docs/TEST-INVENTORY.md: {rel_path} is cited nowhere: add a row naming `{test_name}`")

    # 4. Every rule of FOR-AGENTS.md's "Working well" has a row naming its tests (checked above), or `advice` or `gap`.
    working_well = _section(_read("FOR-AGENTS.md"), "FOR-AGENTS.md", "Working well")
    rules = [match.group(1) for match in _RULE_BULLET_RE.finditer(working_well)]
    rule_rows = _table(_section(inventory, "docs/TEST-INVENTORY.md", "Rules and their tests"))
    for rule in rules:
        count = sum(1 for row in rule_rows if row and row[0] == rule)
        if count == 0:
            errors.append(
                f'FOR-AGENTS.md: the rule "{rule}" has no row in "Rules and their tests" of docs/TEST-INVENTORY.md'
            )
        elif count > 1:
            errors.append(f'docs/TEST-INVENTORY.md: "Rules and their tests" has {count} rows for "{rule}"')

    rule_set = set(rules)
    for row in rule_rows:
        if not row:
            continue
        rule = row[0]
        tests = row[1] if len(row) > 1 else ""
        if rule not in rule_set:
            errors.append(
                f'docs/TEST-INVENTORY.md: "Rules and their tests" has a row for "{rule}", '
                'which is not a rule of FOR-AGENTS.md\'s "Working well"'
            )
        if _ADVICE_OR_GAP_RE.match(tests) is None and _NAMED_TEST_RE.search(tests) is None:
            errors.append(
                f'docs/TEST-INVENTORY.md: the rule "{rule}" names no test, and is not marked advice or gap'
            )

    return {
        "errors": list(dict.fromkeys(errors)),
        "summary": (
            f"test-inventory: {len(rows)} matrix rows, {len(rules)} rules, {len(php_tests)} PHPUnit classes checked; "
            f"{len(spec_files)} specs and {len(test_host_php_tests)} test-host PHPUnit classes cited"
        ),
    }


def main() -> int:
    result = validate_test_inventory(REPO_ROOT)
    if result["errors"]:
        print("\n".join(result["errors"]), file=sys.stderr)
        return 1
    print(result["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
