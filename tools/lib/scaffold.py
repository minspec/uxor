"""Pure Python stdlib library for scaffolding UXor recipes that satisfy repository checks out of the box."""

from collections.abc import Sequence
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any

from tools.kit_identity import kit_identity
from tools.lib.config import load_kit_config, load_project_config
from tools.lib.kit import (
    REPO_ROOT,
    dumps_strict_json,
    load_strict_json,
    read_utf8,
    write_utf8,
)

_KIT_CONFIG = load_kit_config(REPO_ROOT)
_PROJECT_CONFIG = load_project_config(REPO_ROOT)

DEFAULT_RECIPE_SCHEMA: str = _KIT_CONFIG["recipeSchemaUrl"]
DEFAULT_PAGES_URL: str = _PROJECT_CONFIG["docsUrl"]
_UX_RANGE = "^" + _PROJECT_CONFIG["toolchain"]["uxToolkitMin"].removesuffix(".0")

RECIPE_TYPES: tuple[str, ...] = ("component", "block", "layout")

DEFAULT_CATEGORY_BY_TYPE: dict[str, str] = dict(_KIT_CONFIG["defaultCategoryByType"])


def _load_default_categories(root: Path) -> tuple[str, ...]:
    raw = load_strict_json(root / "website" / "resources" / "recipe-categories.json")
    if not isinstance(raw, list) or not raw:
        raise ValueError("website/resources/recipe-categories.json must contain a non-empty JSON array.")
    return tuple(str(entry["title"]).strip() for entry in raw if isinstance(entry, dict) and entry.get("title"))


DEFAULT_CATEGORIES: tuple[str, ...] = _load_default_categories(REPO_ROOT)

RESERVED_TOP_LEVEL_NAMES: frozenset[str] = _KIT_CONFIG["reservedTopLevelNames"]

_RECIPE_SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z", re.ASCII)
_PASCAL_NAME_RE = re.compile(r"^[A-Z][A-Za-z0-9]*\Z", re.ASCII)
_RECIPES_GROUP_RE = re.compile(r"^## (.+)\Z", re.MULTILINE)
_FORBIDDEN_CONTROL_OR_BIDI_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)
_FORBIDDEN_TEMPLATE_DELIMITERS: tuple[str, ...] = (
    "{{",
    "}}",
    "{%",
    "%}",
    "{#",
    "#}",
    "<",
    ">",
    "```",
    "~~~",
)


@dataclass(frozen=True)
class ScaffoldSpec:
    """Validated parameters for scaffolding a new UXor recipe."""

    slug: str
    recipe_type: str
    name: str
    title: str
    summary: str
    category: str
    stimulus: bool = False
    php: bool = False
    with_test: bool = True

    @property
    def snake_name(self) -> str:
        return slug_to_snake(self.slug)

    @property
    def controller_id(self) -> str:
        return f"uxor-{self.slug}"

    @property
    def controller_filename(self) -> str:
        return f"uxor_{self.snake_name}_controller.js"

    @property
    def manifest_type(self) -> str:
        # Symfony UX Toolkit RecipeType only permits "component" or "block" (docs/NOTES.md).
        return "block" if self.recipe_type == "block" else "component"


def slug_to_pascal(slug: str) -> str:
    """Convert a ``lower-kebab-case`` recipe slug into ``PascalCase``."""
    return "".join(part.capitalize() for part in slug.split("-") if part)


def slug_to_title(slug: str) -> str:
    """Convert a ``lower-kebab-case`` recipe slug into a human Title."""
    return " ".join(part.capitalize() for part in slug.split("-") if part)


def slug_to_snake(slug: str) -> str:
    """Convert a ``lower-kebab-case`` recipe slug into ``snake_case``."""
    return slug.replace("-", "_")


def read_recipe_schema(root: str | os.PathLike[str] = REPO_ROOT) -> str:
    """Read the pinned Symfony UX Toolkit recipe JSON schema URL from the repository."""
    root_path = Path(root)
    preferred = root_path / "stat-card" / "manifest.json"
    candidates: list[Path] = [preferred] if preferred.is_file() and not preferred.is_symlink() else []
    if not candidates and root_path.is_dir():
        for entry in sorted(root_path.iterdir()):
            manifest = entry / "manifest.json"
            if entry.is_dir() and not entry.is_symlink() and manifest.is_file() and not manifest.is_symlink():
                candidates.append(manifest)
                break
    for manifest_path in candidates:
        try:
            data = load_strict_json(manifest_path)
        except (OSError, ValueError):
            continue
        schema = data.get("$schema") if isinstance(data, dict) else None
        if isinstance(schema, str) and schema.strip():
            return schema.strip()
    return DEFAULT_RECIPE_SCHEMA


def read_pages_url(root: str | os.PathLike[str] = REPO_ROOT) -> str:
    """Read the GitHub Pages base URL from root ``manifest.json``, falling back to UXor's default."""
    manifest_path = Path(root) / "manifest.json"
    if manifest_path.is_file() and not manifest_path.is_symlink():
        try:
            identity = kit_identity(load_strict_json(manifest_path))
            return str(identity["pages"])
        except (OSError, ValueError, KeyError):
            pass
    return DEFAULT_PAGES_URL


def read_recipe_categories(root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Read the ordered recipe group headings from ``docs/RECIPES.md`` (or return UXor defaults)."""
    recipes_doc = Path(root) / "docs" / "RECIPES.md"
    if recipes_doc.is_file() and not recipes_doc.is_symlink():
        try:
            text = read_utf8(recipes_doc)
        except OSError:
            text = ""
        headings = [match.group(1).strip() for match in _RECIPES_GROUP_RE.finditer(text)]
        if headings:
            return headings
    return list(DEFAULT_CATEGORIES)


def _default_summary(recipe_type: str, title: str) -> str:
    if recipe_type == "block":
        return f"A ready-made {title.lower()} block built with UXor theme roles."
    if recipe_type == "layout":
        return f"A page layout extending UXor's base layout for {title.lower()} screens."
    return f"A reusable {title.lower()} component styled with UXor theme roles."


def _validate_display_text(value: str, label: str) -> str:
    """Reject control/bidi chars and Twig/HTML/Markdown delimiter breakouts in single-line text."""
    bad_char = _FORBIDDEN_CONTROL_OR_BIDI_RE.search(value)
    if bad_char is not None:
        codepoint = f"U+{ord(bad_char.group(0)):04X}"
        raise ValueError(
            f"Recipe {label} must be a single line without control or bidirectional characters (found {codepoint})."
        )
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"Recipe {label} must be a non-empty single line.")
    for token in _FORBIDDEN_TEMPLATE_DELIMITERS:
        if token in cleaned:
            raise ValueError(
                f"Recipe {label} cannot contain template, HTML, or Markdown fence delimiter {token!r}."
            )
    return cleaned


def _js_string(value: str) -> str:
    """Encode ``value`` as a JavaScript/TypeScript double-quoted string literal."""
    return json.dumps(value, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _twig_single_quoted(value: str) -> str:
    """Encode ``value`` as a Twig single-quoted string literal (no ``#{...}`` interpolation)."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def build_spec(
    slug: str,
    *,
    recipe_type: str = "component",
    name: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    category: str | None = None,
    stimulus: bool = False,
    php: bool = False,
    with_test: bool = True,
    root: str | os.PathLike[str] = REPO_ROOT,
) -> ScaffoldSpec:
    """Validate CLI inputs and construct an immutable ``ScaffoldSpec``."""
    clean_slug = slug.strip()
    if not clean_slug or _RECIPE_SLUG_RE.match(clean_slug) is None:
        raise ValueError(
            f"Invalid recipe slug {slug!r}: use lower-kebab-case starting with a letter (for example 'status-pill')."
        )
    if clean_slug in RESERVED_TOP_LEVEL_NAMES:
        raise ValueError(f"Recipe slug {clean_slug!r} conflicts with a reserved top-level repository directory.")

    clean_type = recipe_type.strip().lower()
    if clean_type not in RECIPE_TYPES:
        raise ValueError(f"Invalid recipe type {recipe_type!r}: expected one of {', '.join(RECIPE_TYPES)}.")

    resolved_name = name.strip() if name is not None else slug_to_pascal(clean_slug)
    if not resolved_name or _PASCAL_NAME_RE.match(resolved_name) is None:
        raise ValueError(
            f"Invalid component/class name {resolved_name!r}: use PascalCase ASCII letters and digits (for example 'StatusPill')."
        )

    raw_title = title if title is not None else slug_to_title(clean_slug)
    resolved_title = _validate_display_text(raw_title, "title")

    raw_summary = summary if summary is not None else _default_summary(clean_type, resolved_title)
    resolved_summary = _validate_display_text(raw_summary, "summary")

    known_categories = read_recipe_categories(root)
    if category is None or not category.strip():
        default_cat = DEFAULT_CATEGORY_BY_TYPE[clean_type]
        resolved_category = default_cat if default_cat in known_categories else known_categories[0]
    else:
        raw_cat = category.strip()
        by_lower = {entry.lower(): entry for entry in known_categories}
        matched = by_lower.get(raw_cat.lower())
        if matched is None:
            raise ValueError(
                f"Unknown recipe category {category!r}: choose one of {', '.join(known_categories)}."
            )
        resolved_category = matched

    return ScaffoldSpec(
        slug=clean_slug,
        recipe_type=clean_type,
        name=resolved_name,
        title=resolved_title,
        summary=resolved_summary,
        category=resolved_category,
        stimulus=stimulus,
        php=php,
        with_test=with_test,
    )


def _render_manifest(spec: ScaffoldSpec, schema_url: str) -> str:
    copy_files: dict[str, str] = {}
    if spec.stimulus:
        copy_files["assets/"] = "assets/"
    if spec.php:
        copy_files["src/"] = "src/"
    copy_files["templates/"] = "templates/"

    dependencies: dict[str, list[str]] = {}
    if spec.recipe_type == "layout":
        dependencies["recipe"] = ["layouts"]
    else:
        dependencies["recipe"] = ["attributes"]
        dependencies["composer"] = [
            "twig/extra-bundle",
            "twig/html-extra:^3.24.0",
            f"symfony/ux-twig-component:{_UX_RANGE}",
            "tales-from-a-dev/twig-tailwind-extra:^1.3.0",
        ]

    payload: dict[str, Any] = {
        "$schema": schema_url,
        "type": spec.manifest_type,
        "name": spec.name,
        "copy-files": copy_files,
        "dependencies": dependencies,
    }
    return dumps_strict_json(payload, indent=4) + "\n"


def _render_component_template(spec: ScaffoldSpec) -> str:
    lines: list[str] = []
    if spec.php:
        lines.append(
            f"{{#- Template for App\\UXor\\{spec.name}\\{spec.name}; public component properties live on the PHP class. -#}}"
        )
    else:
        lines.extend(
            [
                "{%- props",
                "    ## 'default'|'subtle' The visual style variant.",
                "    variant = 'default'",
                "-%}",
            ]
        )

    lines.extend(
        [
            "{%- set attributes = attributes|uxor_safe_attributes -%}",
            "{%- set style = html_cva(",
            "    base: 'rounded-base border px-4 py-3 text-sm',",
            "    variants: {",
            "        variant: {",
            "            default: 'bg-neutral-primary-soft border-default text-heading',",
            "            subtle: 'bg-neutral-secondary-medium border-default-medium text-body',",
            "        },",
            "    },",
            ") -%}",
        ]
    )

    defaults_lines = [
        "    {{ attributes.defaults({",
        "        class: style.apply({variant: variant})|tailwind_classes,",
    ]
    if spec.stimulus:
        defaults_lines.extend(
            [
                f"        'data-controller': '{spec.controller_id}',",
                f"        'data-{spec.controller_id}-active-value': 'false',",
            ]
        )
    defaults_lines.append("    }) }}")

    lines.append("<div")
    if spec.stimulus:
        lines.append(f'    data-{spec.controller_id}-target="root"')
    lines.extend(defaults_lines)
    lines.extend(
        [
            ">",
            f"    {{##- The {spec.title} content. -#}}",
            "    {%- block content %}{% endblock -%}",
            "</div>",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_block_template(spec: ScaffoldSpec) -> str:
    lines: list[str] = []
    if spec.php:
        lines.append(
            f"{{#- Template for App\\UXor\\{spec.name}\\{spec.name}; public component properties live on the PHP class. -#}}"
        )
    else:
        lines.extend(
            [
                "{%- props",
                "    ## string|null Optional heading rendered at the top of the section.",
                "    heading = null,",
                "    ## string|null Optional supporting description shown below the heading.",
                "    description = null,",
                "    ## 'default'|'subtle' The visual style variant.",
                "    variant = 'default'",
                "-%}",
            ]
        )

    lines.extend(
        [
            "{%- set attributes = attributes|uxor_safe_attributes -%}",
            "{%- set style = html_cva(",
            "    base: 'rounded-base border p-6 space-y-4',",
            "    variants: {",
            "        variant: {",
            "            default: 'bg-neutral-primary-soft border-default text-body',",
            "            subtle: 'bg-neutral-secondary-medium border-default-medium text-body',",
            "        },",
            "    },",
            ") -%}",
        ]
    )

    defaults_lines = [
        "    {{ attributes.defaults({",
        "        class: style.apply({variant: variant})|tailwind_classes,",
    ]
    if spec.stimulus:
        defaults_lines.extend(
            [
                f"        'data-controller': '{spec.controller_id}',",
                f"        'data-{spec.controller_id}-active-value': 'false',",
            ]
        )
    defaults_lines.append("    }) }}")

    lines.append("<section")
    if spec.stimulus:
        lines.append(f'    data-{spec.controller_id}-target="root"')
    lines.extend(defaults_lines)
    lines.extend(
        [
            ">",
            "    {%- if heading is not null or description is not null %}",
            '        <div class="space-y-1">',
            "            {%- if heading is not null %}",
            '                <h2 class="text-lg font-semibold text-heading">{{ heading }}</h2>',
            "            {%- endif %}",
            "            {%- if description is not null %}",
            '                <p class="text-sm text-body">{{ description }}</p>',
            "            {%- endif %}",
            "        </div>",
            "    {%- endif %}",
            "    <div>",
            f"        {{##- The {spec.title} body content. -#}}",
            "        {%- block content %}{% endblock -%}",
            "    </div>",
            "</section>",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_layout_template(spec: ScaffoldSpec) -> str:
    ctrl_attrs = (
        f' data-controller="{spec.controller_id}" data-{spec.controller_id}-target="root"'
        if spec.stimulus
        else ""
    )
    return "\n".join(
        [
            "{% extends 'layouts/base.html.twig' %}",
            "",
            "{##- The layout around the page content. -#}",
            "{% block body %}",
            f'    <main class="min-h-svh bg-neutral-primary text-body"{ctrl_attrs}>',
            '        <div class="mx-auto max-w-5xl px-4 py-8">',
            f"            {{##- The {spec.title} page content. -#}}",
            "            {%- block content %}{% endblock -%}",
            "        </div>",
            "    </main>",
            "{% endblock %}",
            "",
        ]
    )


def _render_stimulus_controller(spec: ScaffoldSpec) -> str:
    return "\n".join(
        [
            "import { Controller } from '@hotwired/stimulus';",
            "",
            "/**",
            f" * Interactive behavior for `{spec.name}`.",
            " *",
            " * @target root   The root element managed by this controller.",
            " * @value  active Whether the interactive state is active.",
            f" * @action toggle Toggles the active state and dispatches `{spec.controller_id}:toggle`.",
            " */",
            "export default class extends Controller {",
            "    static targets = ['root'];",
            "    static values = {",
            "        active: { type: Boolean, default: false },",
            "    };",
            "",
            "    connect() {",
            "        this.#sync();",
            "    }",
            "",
            "    disconnect() {",
            "        if (this.hasRootTarget) {",
            "            this.rootTarget.removeAttribute('data-state');",
            "        }",
            "    }",
            "",
            "    toggle() {",
            "        this.activeValue = !this.activeValue;",
            "        this.#sync();",
            "        this.dispatch('toggle', { detail: { active: this.activeValue } });",
            "    }",
            "",
            "    #sync() {",
            "        if (this.hasRootTarget) {",
            "            this.rootTarget.dataset.state = this.activeValue ? 'active' : 'inactive';",
            "        }",
            "    }",
            "}",
            "",
        ]
    )


def _render_php_class(spec: ScaffoldSpec) -> str:
    if spec.recipe_type == "layout":
        return "\n".join(
            [
                "<?php",
                "",
                "declare(strict_types=1);",
                "",
                f"namespace App\\UXor\\{spec.name};",
                "",
                "/**",
                f" * Configuration value object for the `{spec.slug}` layout.",
                " */",
                f"final readonly class {spec.name}",
                "{",
                "    public function __construct(",
                "        public string $title = '',",
                "    ) {",
                "    }",
                "}",
                "",
            ]
        )

    props: list[str] = []
    if spec.recipe_type == "block":
        props.extend(
            [
                "    /** Optional heading rendered at the top of the section. */",
                "    public ?string $heading = null;",
                "",
                "    /** Optional supporting description shown below the heading. */",
                "    public ?string $description = null;",
                "",
            ]
        )
    props.extend(
        [
            "    /** @var 'default'|'subtle' The visual style variant. */",
            "    public string $variant = 'default';",
        ]
    )

    return "\n".join(
        [
            "<?php",
            "",
            "declare(strict_types=1);",
            "",
            f"namespace App\\UXor\\{spec.name};",
            "",
            "use Symfony\\UX\\TwigComponent\\Attribute\\AsTwigComponent;",
            "",
            "/**",
            f" * Twig component backing `templates/components/{spec.name}.html.twig`.",
            " */",
            f"#[AsTwigComponent(name: '{spec.name}', template: 'components/{spec.name}.html.twig')]",
            f"final class {spec.name}",
            "{",
            *props,
            "}",
            "",
        ]
    )


def _render_readme(spec: ScaffoldSpec, pages_url: str) -> str:
    source_note = (
        f"[Find this recipe in the latest published catalog]({pages_url}?recipe={spec.slug}#recipes). "
        f"To install `{spec.slug}` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). "
        "<!-- recipe-source-note -->"
    )

    lines: list[str] = [
        f"# {spec.title}",
        "",
        spec.summary,
        "",
    ]

    if spec.recipe_type == "component":
        lines.extend(
            [
                '```twig {"preview":true}',
                '<div class="flex flex-wrap items-center justify-center gap-4">',
                f"    <twig:{spec.name}>{spec.title}</twig:{spec.name}>",
                f'    <twig:{spec.name} variant="subtle">Subtle {spec.title.lower()}</twig:{spec.name}>',
                "</div>",
                "```",
                "",
            ]
        )
    elif spec.recipe_type == "block":
        needs_heading_var = '"' in spec.title or "\\" in spec.title
        heading_lines = [f"{{% set heading = {_twig_single_quoted(spec.title)} %}}"] if needs_heading_var else []
        heading_attr = ':heading="heading"' if needs_heading_var else f'heading="{spec.title}"'
        lines.extend(
            [
                '```twig {"preview":true}',
                *heading_lines,
                '<div class="w-full max-w-2xl">',
                f'    <twig:{spec.name} {heading_attr} description="Supporting overview text.">',
                '        <p class="text-sm text-body">Block content goes here.</p>',
                f"    </twig:{spec.name}>",
                "</div>",
                "```",
                "",
            ]
        )

    lines.extend(
        [
            "## Installation",
            "",
            "::: installation",
            "",
            source_note,
            "",
            "## Usage",
            "",
        ]
    )

    if spec.recipe_type == "layout":
        lines.extend(
            [
                f"Extend `layouts/{spec.slug}.html.twig` from a page template:",
                "",
                "```twig",
                f"{{% extends 'layouts/{spec.slug}.html.twig' %}}",
                "",
                f"{{% block title %}}{spec.title}{{% endblock %}}",
                "{% block content %}",
                f'    <h1 class="text-2xl font-semibold text-heading">{spec.title}</h1>',
                "{% endblock %}",
                "```",
                "",
                "## Blocks",
                "",
                "| Block | Purpose |",
                "|---|---|",
                "| `body` | Wraps the layout shell around `content`. |",
                "| `content` | Main page content rendered inside `<main>`. |",
            ]
        )
    elif spec.recipe_type == "block":
        needs_heading_var = '"' in spec.title or "\\" in spec.title
        heading_lines = [f"{{% set heading = {_twig_single_quoted(spec.title)} %}}"] if needs_heading_var else []
        heading_attr = ':heading="heading"' if needs_heading_var else f'heading="{spec.title}"'
        lines.extend(
            [
                "```twig",
                *heading_lines,
                f"<twig:{spec.name}",
                f"    {heading_attr}",
                '    description="Supporting overview text."',
                '    variant="default | subtle"',
                ">",
                "    Block content",
                f"</twig:{spec.name}>",
                "```",
            ]
        )
    else:
        lines.extend(
            [
                "```twig",
                f'<twig:{spec.name} variant="default | subtle">',
                f"    {spec.title}",
                f"</twig:{spec.name}>",
                "```",
            ]
        )

    if spec.stimulus:
        lines.extend(
            [
                "",
                "### Stimulus controller",
                "",
                f"Attaches `{spec.controller_id}` (`assets/controllers/{spec.controller_filename}`), supporting `toggle` and dispatching `{spec.controller_id}:toggle`.",
            ]
        )

    if spec.php:
        lines.extend(
            [
                "",
                "### PHP class",
                "",
                f"Ships `App\\UXor\\{spec.name}\\{spec.name}` under `src/UXor/{spec.name}/{spec.name}.php`.",
            ]
        )

    if spec.recipe_type != "layout":
        lines.extend(
            [
                "",
                "## API Reference",
                "",
                "::: api-reference",
            ]
        )

    return "\n".join(lines) + "\n"


def _render_test_stub(spec: ScaffoldSpec) -> str:
    if spec.recipe_type == "layout":
        describe_label = _js_string(f"{spec.slug} layout")
        test_label = _js_string(f"renders a page extending layouts/{spec.slug}.html.twig")
        return "\n".join(
            [
                "import { expect, test } from '../../tests/e2e/fixtures';",
                "",
                f"test.describe({describe_label}, () => {{",
                f"    test.fixme({test_label}, async ({{ page }}) => {{",
                "        // Wire a fixture route in test-host/ before enabling this test.",
                "        await page.goto('/lab');",
                "        await expect(page.locator('main')).toBeVisible();",
                "    });",
                "});",
                "",
            ]
        )

    recipe_id = _js_string(f"uxor/{spec.slug}")
    example_id = _js_string(f"uxor/{spec.slug}/default")
    title_literal = _js_string(spec.title)
    assertions = [f"        await expect(page.getByText({title_literal}, {{ exact: true }})).toBeVisible();"]
    if spec.stimulus:
        selector = _js_string(f'[data-controller~="{spec.controller_id}"]')
        assertions.append(
            f"        await expect(page.locator({selector}).first()).toHaveAttribute('data-state', 'inactive');"
        )

    return "\n".join(
        [
            "import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';",
            "",
            f"describeRecipe({recipe_id}, () => {{",
            "    test('renders the default example cleanly', async ({ page, gotoExample }) => {",
            f"        await gotoExample({example_id});",
            "",
            *assertions,
            "    });",
            "});",
            "",
        ]
    )


def plan_recipe_files(spec: ScaffoldSpec, *, root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, str]:
    """Generate the mapping of repo-relative file paths to UTF-8 contents for ``spec``."""
    schema_url = read_recipe_schema(root)
    pages_url = read_pages_url(root)
    files: dict[str, str] = {}

    files[f"{spec.slug}/manifest.json"] = _render_manifest(spec, schema_url)
    files[f"{spec.slug}/README.md"] = _render_readme(spec, pages_url)

    if spec.recipe_type == "layout":
        files[f"{spec.slug}/templates/layouts/{spec.slug}.html.twig"] = _render_layout_template(spec)
    elif spec.recipe_type == "block":
        files[f"{spec.slug}/templates/components/{spec.name}.html.twig"] = _render_block_template(spec)
    else:
        files[f"{spec.slug}/templates/components/{spec.name}.html.twig"] = _render_component_template(spec)

    if spec.stimulus:
        files[f"{spec.slug}/assets/controllers/{spec.controller_filename}"] = _render_stimulus_controller(spec)

    if spec.php:
        files[f"{spec.slug}/src/UXor/{spec.name}/{spec.name}.php"] = _render_php_class(spec)

    if spec.with_test:
        files[f"{spec.slug}/tests/{spec.slug}.spec.ts"] = _render_test_stub(spec)

    return dict(sorted(files.items()))


def _assert_within_root(root_real: str, candidate: Path, label: str) -> None:
    resolved = os.path.realpath(candidate)
    if resolved != root_real and not resolved.startswith(root_real + os.sep):
        raise ValueError(f"Refusing path outside repository root: {label}")


def write_recipe_files(
    spec: ScaffoldSpec,
    files: dict[str, str],
    *,
    root: str | os.PathLike[str] = REPO_ROOT,
    dry_run: bool = False,
    force: bool = False,
) -> list[str]:
    """Write planned files to ``root/<slug>/``, refusing existing dirs unless ``force=True``."""
    root_path = Path(root).resolve()
    root_real = os.path.realpath(root_path)
    target_dir = root_path / spec.slug

    if target_dir.is_symlink():
        raise ValueError(f"Refusing to write into symlinked directory: {spec.slug}/")
    _assert_within_root(root_real, target_dir, f"{spec.slug}/")

    if target_dir.exists() and not force:
        raise FileExistsError(
            f"Target recipe directory already exists: {spec.slug}/ (pass --force to overwrite)."
        )

    ordered_paths = sorted(files.keys())
    if dry_run:
        return ordered_paths

    for rel_path in ordered_paths:
        dest = root_path / rel_path
        # Check every intermediate path segment under root_path for symlinks before writing.
        cur = root_path
        for part in Path(rel_path).parts:
            cur = cur / part
            if cur.is_symlink():
                raise ValueError(f"Refusing to write through symlink: {rel_path}")
        _assert_within_root(root_real, dest, rel_path)
        write_utf8(dest, files[rel_path])

    return ordered_paths


def format_next_steps(
    spec: ScaffoldSpec,
    paths: Sequence[str],
    *,
    dry_run: bool = False,
) -> str:
    """Format a concise summary and next-steps checklist for the contributor."""
    action = "Would create" if dry_run else "Created"
    lines: list[str] = [
        f"{action} {len(paths)} file(s) for recipe '{spec.slug}' ({spec.recipe_type}):",
        *(f"  {path}" for path in paths),
        "",
        "Next steps:",
    ]

    step = 1
    if spec.recipe_type == "layout":
        lines.append(
            f"  {step}. Review {spec.slug}/manifest.json "
            '(note: Symfony UX Toolkit uses "type": "component" for layout recipes).'
        )
    else:
        lines.append(
            f"  {step}. Refine {spec.slug}/manifest.json, templates, and README examples "
            "(root manifest.json stays unchanged unless kit metadata changes)."
        )
    step += 1

    star = " ✦" if spec.stimulus else ""
    table_summary = spec.summary.replace("|", "\\|")
    row = f"| [`{spec.slug}`](../{spec.slug}/README.md){star} | {table_summary} |"
    lines.append(
        f"  {step}. Register `{spec.slug}` in docs/RECIPES.md under `## {spec.category}`:"
    )
    lines.append(f"       {row}")
    lines.append("     Then refresh generated indexes:")
    lines.append("       python3 -I -S -B tools/llms_txt.py")
    step += 1

    if spec.php:
        lines.append(
            f"  {step}. Autoload the PHP namespace in test-host/composer.json (`autoload.psr-4`), "
            f"register it in test-host/config/services.yaml (`services`), and add `{spec.slug}/src` to mago.toml:"
        )
        lines.append(f'       "App\\\\UXor\\\\{spec.name}\\\\": "../{spec.slug}/src/UXor/{spec.name}/"')
        lines.append("     In test-host/config/services.yaml (under `services:`):")
        lines.append(f"       App\\UXor\\{spec.name}\\:")
        lines.append(f"           resource: '../../{spec.slug}/src/UXor/{spec.name}/'")
        step += 1

    lines.append(f"  {step}. Rebuild Tailwind CSS for the test host (recipes load directly from `<recipe>/`):")
    lines.append("       (cd test-host && php bin/console tailwind:build)")
    step += 1

    if spec.recipe_type != "layout":
        lines.append(f"  {step}. Record screenshot baselines and run the recipe spec:")
        lines.append("       npx playwright test --project=examples --update-snapshots=missing")
        step += 1

    inv_hint = (
        f"add `{spec.slug}` to the controller matrix and cite `recipe:{spec.slug}`"
        if spec.stimulus and spec.with_test
        else (
            f"add `{spec.slug}` to the controller matrix"
            if spec.stimulus
            else f"cite `recipe:{spec.slug}`"
        )
    )
    if spec.stimulus or spec.with_test:
        lines.append(
            f"  {step}. Update config/tests/inventory.json ({inv_hint}), run `python3 -I -S -B tools/test_inventory.py --write`, and add a CHANGELOG.md entry under `## [Unreleased]`."
        )
        step += 1

    lines.append(f"  {step}. Run local checks before committing:")
    lines.append("       ./tools/check --changed")
    lines.append("       ./tools/check")

    return "\n".join(lines)
