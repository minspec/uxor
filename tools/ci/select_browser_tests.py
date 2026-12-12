#!/usr/bin/env python3
"""Targeted browser test selection and feature-branch fresh-install closure scoping.

Standalone Python 3.12 stdlib module (compatible with git sparse-checkout and
extraction from a trusted comparison base via `git show <base>:tools/ci/select_browser_tests.py`).

Two subcommands:
  scope   Compute browser test scope (mode: targeted|full, shards: 1..3|8) and
          whether feature-branch fresh-install can be skipped for edits strictly
          outside the transitive installed-recipe closure.
  filter  Filter Playwright's `--list --reporter=json` output down to the exact
          targeted tests, failing closed if zero tests match or any changed
          recipe/spec matches zero tests.

Usage:
  python3 -I -S -B tools/ci/select_browser_tests.py scope [options]
  python3 -I -S -B tools/ci/select_browser_tests.py filter --list <all.json> --scope <scope.json> --out <selected.json>
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
import json
import math
import os
from pathlib import Path
import posixpath
import re
import shlex
import subprocess
import sys
import tempfile
from typing import Any

DEFAULT_SHARDS = 8
MAX_TARGETED_SHARDS = 3
SHARD_THRESHOLDS_S: tuple[tuple[float, int], ...] = (
    (220.0, 1),
    (450.0, 2),
    (650.0, 3),
)
DEFAULT_UNTIMED_MS = 1000
SCHEMA = 1

_BROWSER_SCOPE_CONFIG_REL = "config/ci/browser-scope.json"

# Fallback constants only used when inspecting an older revision that predates config/ci/browser-scope.json.
_DEFAULT_FOUNDATIONAL_RECIPES: frozenset[str] = frozenset({"theme", "layouts", "theme-toggle", "attributes"})
_DEFAULT_GLOBAL_EXACT_PATHS: frozenset[str] = frozenset(
    {
        ".github/workflows/ci.yml",
        "config/ci/browser-scope.json",
        "config/ci/playwright-image.json",
        "config/ci/shard-timings.json",
        "config/tests/lab-pages.json",
        "kit.css",
        "kit.js",
        "manifest.json",
        "playwright.config.ts",
        "package.json",
        "package-lock.json",
        "tests/e2e/fixtures.ts",
        "tests/e2e/examples/fixtures.ts",
        "tests/e2e/examples/placeholder.png",
        "tests/e2e/inventory.ts",
        "tests/e2e/transitions.ts",
        "tests/e2e/counts.ts",
        "tests/e2e/contrast.ts",
        "tests/e2e/calendar.ts",
        "tests/e2e/chart-helpers.ts",
        "tests/e2e/data-table.ts",
        "tests/e2e/files.ts",
        "tests/e2e/prepare-tests.mjs",
        "tests/e2e/playwright-image.mjs",
        "tests/e2e/coverage.ts",
        "tests/e2e/leak-detector.mjs",
        "tools/sync-test-host",
        "tools/test-host-php",
    }
)
_DEFAULT_GLOBAL_PREFIXES: tuple[str, ...] = ("test-host/", "tools/ci/", "tools/kit/")


def _parse_browser_scope_rules(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping) or raw.get("version") != 1:
        raise ValueError("config/ci/browser-scope.json must be a version 1 JSON object")

    def _str_set(key: str) -> frozenset[str]:
        val = raw.get(key)
        if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
            raise ValueError(f"config/ci/browser-scope.json: {key} must be a non-empty list of strings")
        return frozenset(x.strip() for x in val)

    def _str_tuple(key: str) -> tuple[str, ...]:
        val = raw.get(key)
        if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
            raise ValueError(f"config/ci/browser-scope.json: {key} must be a non-empty list of strings")
        return tuple(x.strip() for x in val)

    return {
        "foundational": _str_set("foundationalRecipes"),
        "global_exact": _str_set("globalExactPaths"),
        "global_prefixes": _str_tuple("globalPrefixes"),
        "non_browser_tools_exact": _str_set("nonBrowserToolsExactPaths"),
        "non_browser_tools_prefixes": _str_tuple("nonBrowserToolsPrefixes"),
        "non_browser_config_exact": _str_set("nonBrowserConfigExactPaths"),
        "non_browser_github_exact": _str_set("nonBrowserGithubExactPaths"),
    }


def _reject_early_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _load_default_browser_scope_rules() -> dict[str, Any]:
    cfg_path = Path(__file__).resolve().parents[2] / _BROWSER_SCOPE_CONFIG_REL
    if cfg_path.is_file() and not cfg_path.is_symlink():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"), parse_constant=_reject_early_json_constant)
            return _parse_browser_scope_rules(raw)
        except (OSError, UnicodeDecodeError, ValueError):
            pass
    return {
        "foundational": _DEFAULT_FOUNDATIONAL_RECIPES,
        "global_exact": _DEFAULT_GLOBAL_EXACT_PATHS,
        "global_prefixes": _DEFAULT_GLOBAL_PREFIXES,
        "non_browser_tools_exact": frozenset(),
        "non_browser_tools_prefixes": (),
        "non_browser_config_exact": frozenset(),
        "non_browser_github_exact": frozenset(),
    }


_DEFAULT_SCOPE_RULES: dict[str, Any] = _load_default_browser_scope_rules()
FOUNDATIONAL_RECIPES: frozenset[str] = _DEFAULT_SCOPE_RULES["foundational"]
_GLOBAL_EXACT_PATHS: frozenset[str] = _DEFAULT_SCOPE_RULES["global_exact"]
_GLOBAL_PREFIXES: tuple[str, ...] = _DEFAULT_SCOPE_RULES["global_prefixes"]
_NON_BROWSER_TOOLS_EXACT_PATHS: frozenset[str] = _DEFAULT_SCOPE_RULES["non_browser_tools_exact"]
_NON_BROWSER_TOOLS_PREFIXES: tuple[str, ...] = _DEFAULT_SCOPE_RULES["non_browser_tools_prefixes"]
_NON_BROWSER_CONFIG_EXACT_PATHS: frozenset[str] = _DEFAULT_SCOPE_RULES["non_browser_config_exact"]
_NON_BROWSER_GITHUB_EXACT_PATHS: frozenset[str] = _DEFAULT_SCOPE_RULES["non_browser_github_exact"]


def _is_non_browser_infra_path(path: str, rules: Mapping[str, Any] | None = None) -> bool:
    """Return True only for reviewed non-browser tools/, config/, and .github/ paths."""
    active = rules if rules is not None else _DEFAULT_SCOPE_RULES
    return (
        path in active["non_browser_tools_exact"]
        or path in active["non_browser_config_exact"]
        or path in active["non_browser_github_exact"]
        or any(path.startswith(prefix) for prefix in active["non_browser_tools_prefixes"])
    )


def _resolve_scope_rules(repo_root: Path, base_source: Any | None) -> dict[str, Any]:
    """Load browser-scope rules from the trusted base revision (never PR HEAD when base_source is given)."""
    if base_source is not None:
        raw_text = base_source.read_text(_BROWSER_SCOPE_CONFIG_REL)
        if raw_text is not None:
            return _parse_browser_scope_rules(loads_strict_json(raw_text))
        return _DEFAULT_SCOPE_RULES
    cfg_path = repo_root / _BROWSER_SCOPE_CONFIG_REL
    if cfg_path.is_file() and not cfg_path.is_symlink():
        return _parse_browser_scope_rules(loads_strict_json(cfg_path.read_text(encoding="utf-8")))
    return _DEFAULT_SCOPE_RULES
_BROWSER_HELPER_RE = re.compile(r"^tests/e2e/(?:browser-[^/]+\.(?:mjs|d\.mts)|[^/]+\.test\.mjs)\Z")
_RECIPE_GLOBAL_STYLE_RE = re.compile(r"^([^/]+)/assets/styles/[^/]+\.css\Z")
_RECIPE_CODE_RE = re.compile(r"^([^/]+)/(?:(?:templates|assets|src|config)/.+|manifest\.json)\Z")
_RECIPE_NON_MANIFEST_CODE_RE = re.compile(r"^([^/]+)/(?:templates|assets|src|config|tests)/.+$")
_RECIPE_README_RE = re.compile(r"^([^/]+)/README\.md\Z")
_RECIPE_SPEC_RE = re.compile(r"^([^/]+)/tests/([^/]+\.spec\.ts)\Z")
_RECIPE_SCREENSHOT_RE = re.compile(r"^([^/]+)/tests/(?:screenshots|[^/]*-snapshots)/[^/]+\.png\Z")
_TOP_E2E_SPEC_RE = re.compile(r"^tests/e2e/([^/]+\.spec\.ts)\Z")
_EXAMPLE_E2E_SPEC_RE = re.compile(r"^tests/e2e/examples/([^/]+\.spec\.ts)\Z")
_LAYOUT_SCREENSHOT_RE = re.compile(r"^tests/e2e/examples/layout-screenshots/[^/]+\.png\Z")
_E2E_SNAPSHOT_RE = re.compile(r"^tests/e2e/([^/]+)\.spec\.ts-snapshots/[^/]+\.png\Z")
_GENERATED_SPEC_RE = re.compile(r"^tests/e2e/examples/recipes/([a-z0-9-]+)\.(.+\.spec\.ts)\Z")

# Dependency extraction patterns applied to lexed code/string tokens (never comments).
_TWIG_COMP_RE = re.compile(r"<twig:([A-Za-z0-9_]+(?::[A-Za-z0-9_]+)*)\b")
_TWIG_TEMPLATE_TAG_RE = re.compile(r"\{%-?\s*(extends|include|use|embed|form_theme)\b([\s\S]*?)-?%\}")
_TWIG_INCLUDE_FN_RE = re.compile(r"(?<![.\w])\binclude\s*\(([^)]*)\)")
_TWIG_QUOTED_TEMPLATE_RE = re.compile(r"""['"]([^'"]+\.html\.twig)['"]""")
_TWIG_FN_RE = re.compile(r"\b(uxor_[a-z0-9_]+)\b")
_DATA_CTRL_RE = re.compile(r"""data-controller\s*=\s*['"]([^'"]+)['"]""")
_UXOR_IDENT_RE = re.compile(r"\b(uxor-[a-z0-9-]+)\b")
_PHP_NS_DECL_RE = re.compile(r"\bnamespace\s+([A-Za-z_][A-Za-z0-9_\\]*)\s*;")
_PHP_NS_REF_RE = re.compile(r"(?<![A-Za-z0-9_\\])\\?(App\\UXor\\[A-Za-z0-9_]+)\b")
_PHP_TWIG_CTOR_RE = re.compile(r"\bnew\s+\\?(?:Twig\\)?Twig(?:Function|Filter)\s*\(\s*\Z")
_PHP_TEMPLATE_STR_RE = re.compile(r"^(?:components|layouts|form)/[A-Za-z0-9_./-]+\.html\.twig\Z")
_JS_IMPORT_CTX_RE = re.compile(r"(?:(?<![.\w$])\bfrom|(?<![.\w$])\bimport(?:\s*\()?)\s*\Z")
_JS_DYN_IMPORT_CALL_RE = re.compile(r"(?<![.\w$])\bimport\s*\(")
_JS_DYN_EXEC_RE = re.compile(r"(?<![.\w$])\b(?:eval|require)\s*\(|\bnew\s+Function\s*\(")
_JS_FROM_AT_END_RE = re.compile(r"(?:^|[;{}])\s*(?:import|export)\b[^;{}]*\bfrom\s*\Z")
_JS_REGEX_BEFORE_KEYWORDS: frozenset[str] = frozenset(
    {"return", "case", "throw", "typeof", "in", "instanceof", "void", "delete", "new", "yield", "await", "of", "else", "do"}
)
_JS_REGEX_BEFORE_PUNCT: frozenset[str] = frozenset("([{,;:!?&=|^~+-*%<>")
_EXAMPLE_FENCE_RE = re.compile(
    r"^```(\S+)[ \t]+(\{[\s\S]*?\})[ \t]*\r?\n([\s\S]*?)\r?\n```[ \t]*\r?$",
    re.MULTILINE,
)

# Install-script validation patterns for strictly fail-closed fresh-install closure scoping.
_RECIPE_SLUG_RE = re.compile(r"^[a-z0-9-]+\Z")
_SHELL_ALLOWED_SOURCE_RE = re.compile(r"""^["']?\$root/tools/tests/install-scenario\.sh["']?\Z""")
_SHELL_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1(?:\s|\Z)")
_SHELL_INSTALL_RECIPES_ASSIGN_RE = re.compile(r"^install_recipes=\(([^)]*)\)\s*\Z")
_SHELL_CONTROL_OP_RE = re.compile(r"[;&|`]|(?:\$\()")
_OVERLAY_RECIPES: frozenset[str] = frozenset({"drawer", "dropdown", "modal"})
_FIT_SPECIAL_RECIPES: frozenset[str] = frozenset({"data-table", "pagination", "navbar", "stat-card", "dashboard-home", "layouts"})

# Dedicated tests/e2e/<spec>.spec.ts -> impacted recipes.
SPEC_RECIPES: dict[str, frozenset[str]] = {
    "tests/e2e/avatar.spec.ts": frozenset({"avatar"}),
    "tests/e2e/button-focus.spec.ts": frozenset({"button"}),
    "tests/e2e/calendar.spec.ts": frozenset({"calendar"}),
    "tests/e2e/chart.spec.ts": frozenset({"chart"}),
    "tests/e2e/date-picker.spec.ts": frozenset({"date-picker"}),
    "tests/e2e/dropdown.spec.ts": frozenset({"dropdown"}),
    "tests/e2e/dropzone.spec.ts": frozenset({"dropzone"}),
    "tests/e2e/editor.spec.ts": frozenset({"editor"}),
    "tests/e2e/forms.spec.ts": frozenset({
        "alert", "autocomplete", "button", "calendar", "checkbox", "date-picker", "dropzone",
        "form-field", "form-theme", "input", "label", "radio", "select", "textarea",
    }),
    "tests/e2e/lab.autocomplete.spec.ts": frozenset({"autocomplete"}),
    "tests/e2e/lab.calendar.spec.ts": frozenset({"calendar"}),
    "tests/e2e/lab.chart.spec.ts": frozenset({"chart"}),
    "tests/e2e/lab.data-table-back.spec.ts": frozenset({"data-table", "data-table-live"}),
    "tests/e2e/lab.data-table-frame.spec.ts": frozenset({"data-table"}),
    "tests/e2e/lab.data-table-interrupt.spec.ts": frozenset({"data-table"}),
    "tests/e2e/lab.data-table-live.spec.ts": frozenset({"data-table-live"}),
    "tests/e2e/lab.date-picker.spec.ts": frozenset({"date-picker"}),
    "tests/e2e/lab.dropzone-options.spec.ts": frozenset({"dropzone"}),
    "tests/e2e/lab.dropzone.spec.ts": frozenset({"dropzone"}),
    "tests/e2e/lab.editor.spec.ts": frozenset({"editor"}),
    "tests/e2e/lab.form-back.spec.ts": frozenset({"autocomplete", "calendar", "date-picker", "form-theme", "input", "label"}),
    "tests/e2e/lab.layouts.spec.ts": frozenset({
        "dashboard-home", "forgot-password", "layouts", "login", "mobile-nav", "nav-menu",
        "navbar", "not-found", "section-nav", "settings-profile", "side-nav", "sidebar",
        "signup", "theme-toggle", "toast",
    }),
    "tests/e2e/lab.live-drawer.spec.ts": frozenset({"drawer"}),
    "tests/e2e/lab.live-form.spec.ts": frozenset({"alert", "form-theme"}),
    "tests/e2e/lab.live-modal.spec.ts": frozenset({"modal"}),
    "tests/e2e/lab.live-table.spec.ts": frozenset({"dropdown", "tooltip"}),
    "tests/e2e/lab.markdown-editor.spec.ts": frozenset({"markdown-editor"}),
    "tests/e2e/lab.mobile-nav.spec.ts": frozenset({"mobile-nav", "navbar", "navigation"}),
    "tests/e2e/lab.nav-menu.spec.ts": frozenset({"mobile-nav", "nav-menu", "navbar", "navigation"}),
    "tests/e2e/lab.permanent-plus-live.spec.ts": frozenset({"turbo"}),
    "tests/e2e/lab.popover.spec.ts": frozenset({"popover"}),
    "tests/e2e/lab.primitives.spec.ts": frozenset({
        "accordion", "command-palette", "confirm-dialog", "copy-button",
        "password-input", "segmented-control", "stepper", "turbo",
    }),
    "tests/e2e/lab.section-nav.spec.ts": frozenset({"navigation", "section-nav", "tabs"}),
    "tests/e2e/lab.side-nav.spec.ts": frozenset({"navigation", "side-nav"}),
    "tests/e2e/lab.tooltip.spec.ts": frozenset({"tooltip"}),
    "tests/e2e/lab.turbo-frame-detail.spec.ts": frozenset({"dropdown", "turbo"}),
    "tests/e2e/lab.turbo-nav.spec.ts": frozenset({"avatar", "navbar", "sidebar", "toast", "turbo"}),
    "tests/e2e/lab.turbo-restore.spec.ts": frozenset({"drawer", "dropdown", "modal", "toast", "tooltip", "turbo"}),
    "tests/e2e/lab.turbo-stream-toast.spec.ts": frozenset({"toast", "turbo"}),
    "tests/e2e/markdown-editor.spec.ts": frozenset({"markdown-editor"}),
    "tests/e2e/oauth.spec.ts": frozenset({"connected-accounts", "oauth", "oauth-provider-button", "social-login"}),
    "tests/e2e/popover.spec.ts": frozenset({"popover"}),
    "tests/e2e/theme-toggle.spec.ts": frozenset({"sidebar", "theme-toggle"}),
}

# Granular lab.value-matrix.spec.ts describe titles -> recipes.
VALUE_MATRIX_GROUPS: dict[str, frozenset[str]] = {
    "a Live data table page (data-table-live, in the URL)": frozenset({"data-table-live"}),
    "a Live data table selection (data-table-live)": frozenset({"data-table-live"}),
    "a calendar in a GET form": frozenset({"calendar"}),
    "a checkbox in a GET form (checkbox)": frozenset({"checkbox"}),
    "a data table form edited and not applied (data-table)": frozenset({"data-table"}),
    "a date picker in a GET form": frozenset({"date-picker"}),
    "a date picker in a POST form": frozenset({"date-picker"}),
    "a drawer left open": frozenset({"drawer"}),
    "a dropdown left open": frozenset({"dropdown"}),
    "a dropzone in a POST form": frozenset({"dropzone"}),
    "a markdown editor in a POST form": frozenset({"markdown-editor"}),
    "a markdown editor in a POST form, with slow tabs": frozenset({"markdown-editor"}),
    "a modal left open": frozenset({"modal"}),
    "a popover left open": frozenset({"popover"}),
    "a side-nav branch opened": frozenset({"side-nav"}),
    "a text field in a GET form (input)": frozenset({"input"}),
    "a text field in a POST form (input)": frozenset({"input"}),
    "a toggle in a POST form": frozenset({"toggle"}),
    "an autocomplete in a GET form": frozenset({"autocomplete"}),
    "an autocomplete in a POST form": frozenset({"autocomplete"}),
    "an editor in a POST form": frozenset({"editor"}),
    "tabs (the selected tab)": frozenset({"tabs"}),
    "the theme toggle": frozenset({"theme-toggle"}),
}
_VALUE_MATRIX_ALL_RECIPES: frozenset[str] = frozenset().union(*VALUE_MATRIX_GROUPS.values())
_VALUE_MATRIX_META_TITLE = "every cell of the matrix is an expectation the site runs, or n/a with a reason"

# Non-preview a11y URL prefix -> recipes.
_A11Y_URL_RULES: tuple[tuple[str, frozenset[str]], ...] = (
    ("/forms", SPEC_RECIPES["tests/e2e/forms.spec.ts"]),
    ("/lab/autocomplete", frozenset({"autocomplete"})),
    ("/lab/live-autocomplete", frozenset({"autocomplete"})),
    ("/lab/calendar-turbo", frozenset({"calendar"})),
    ("/lab/live-calendar", frozenset({"calendar"})),
    ("/lab/chart-", frozenset({"chart"})),
    ("/lab/live-chart", frozenset({"chart"})),
    ("/lab/data-table-live", frozenset({"data-table-live"})),
    ("/lab/data-table-frame", frozenset({"data-table"})),
    ("/lab/date-picker-turbo", frozenset({"date-picker"})),
    ("/lab/live-date-picker", frozenset({"date-picker"})),
    ("/lab/drawer-", frozenset({"drawer"})),
    ("/lab/live-drawer", frozenset({"drawer"})),
    ("/lab/dropdown-", frozenset({"dropdown"})),
    ("/lab/dropzone-", frozenset({"dropzone"})),
    ("/lab/live-dropzone", frozenset({"dropzone"})),
    ("/lab/editor-", frozenset({"editor"})),
    ("/lab/live-editor", frozenset({"editor"})),
    ("/lab/form-back", SPEC_RECIPES["tests/e2e/lab.form-back.spec.ts"]),
    ("/lab/layouts/app", frozenset({"dashboard-home", "layouts", "navbar", "sidebar", "side-nav"})),
    ("/lab/layouts/auth/forgot-password", frozenset({"forgot-password", "layouts"})),
    ("/lab/layouts/auth/login", frozenset({"layouts", "login"})),
    ("/lab/layouts/auth/signup", frozenset({"layouts", "signup"})),
    ("/lab/layouts/blank", frozenset({"layouts"})),
    ("/lab/layouts/error", frozenset({"layouts", "not-found"})),
    ("/lab/layouts/settings", frozenset({"layouts", "section-nav", "settings-profile"})),
    ("/lab/live-form", frozenset({"alert", "form-theme"})),
    ("/lab/live-modal", frozenset({"modal"})),
    ("/lab/live-primitives", SPEC_RECIPES["tests/e2e/lab.primitives.spec.ts"]),
    ("/lab/primitives", SPEC_RECIPES["tests/e2e/lab.primitives.spec.ts"]),
    ("/lab/live-table", frozenset({"dropdown", "tooltip"})),
    ("/lab/live-values", frozenset({"calendar", "dropzone", "editor", "form-field"})),
    ("/lab/markdown-turbo", frozenset({"markdown-editor"})),
    ("/lab/mobile-nav", frozenset({"mobile-nav", "navbar", "navigation"})),
    ("/lab/modal-", frozenset({"modal"})),
    ("/lab/nav-menu", frozenset({"mobile-nav", "nav-menu", "navbar", "navigation"})),
    ("/lab/permanent-plus-live", frozenset({"turbo"})),
    ("/lab/popover-turbo", frozenset({"popover"})),
    ("/lab/section-nav", frozenset({"navigation", "section-nav", "tabs"})),
    ("/lab/side-nav", frozenset({"navigation", "side-nav"})),
    ("/lab/tooltip-", frozenset({"tooltip"})),
    ("/lab/turbo-frame-detail", frozenset({"dropdown", "turbo"})),
    ("/lab/turbo-nav", frozenset({"avatar", "navbar", "sidebar", "toast", "turbo"})),
    ("/lab/turbo-restore", frozenset({"drawer", "dropdown", "modal", "toast", "tooltip", "turbo"})),
    ("/lab/turbo-stream-toast", frozenset({"toast", "turbo"})),
    ("/lab/value-matrix", _VALUE_MATRIX_ALL_RECIPES),
)

# Granular motion.spec.ts title rules (matched case-insensitively on joined title).
_MOTION_TITLE_RULES: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"\bmarkdown editor\b", re.IGNORECASE), frozenset({"markdown-editor"})),
    (re.compile(r"\bnav menu\b", re.IGNORECASE), frozenset({"nav-menu"})),
    (re.compile(r"\bside nav\b", re.IGNORECASE), frozenset({"side-nav"})),
    (re.compile(r"\bsidebar\b", re.IGNORECASE), frozenset({"sidebar"})),
    (re.compile(r"\bprogress bar\b", re.IGNORECASE), frozenset({"progress"})),
    (re.compile(r"\bopt-in change cue\b", re.IGNORECASE), frozenset({"turbo"})),
    (re.compile(r"\bspinner\b.*\bskeleton\b|\bskeleton\b.*\bspinner\b", re.IGNORECASE), frozenset({"skeleton", "spinner"})),
    (re.compile(r"\bskeleton\b", re.IGNORECASE), frozenset({"skeleton"})),
    (re.compile(r"\bspinner\b", re.IGNORECASE), frozenset({"spinner"})),
    (re.compile(r"\bdropdown\b", re.IGNORECASE), frozenset({"dropdown"})),
    (re.compile(r"\bdrawer\b", re.IGNORECASE), frozenset({"drawer"})),
    (re.compile(r"\bmodal\b", re.IGNORECASE), frozenset({"modal"})),
    (re.compile(r"\bpopover\b", re.IGNORECASE), frozenset({"popover"})),
    (re.compile(r"\btabs?\b", re.IGNORECASE), frozenset({"tabs"})),
    (re.compile(r"\btoast\b", re.IGNORECASE), frozenset({"toast"})),
    (re.compile(r"\balert\b", re.IGNORECASE), frozenset({"alert"})),
    (re.compile(r"\bbutton\b", re.IGNORECASE), frozenset({"button"})),
    (re.compile(r"\btable\b", re.IGNORECASE), frozenset({"table"})),
    (re.compile(r"\btoggle\b", re.IGNORECASE), frozenset({"toggle"})),
    (re.compile(r"\btooltip\b", re.IGNORECASE), frozenset({"tooltip"})),
)

# Granular counts.spec.ts title rules.
_COUNTS_TITLE_RULES: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"^dropdown:", re.IGNORECASE), frozenset({"dropdown"})),
    (re.compile(r"^modal:", re.IGNORECASE), frozenset({"modal"})),
    (re.compile(r"^drawer:", re.IGNORECASE), frozenset({"drawer"})),
    (re.compile(r"^data-table-live:", re.IGNORECASE), frozenset({"data-table-live"})),
    (re.compile(r"^data-table\b", re.IGNORECASE), frozenset({"data-table"})),
    (re.compile(r"\bdropdown and tooltip\b", re.IGNORECASE), frozenset({"dropdown", "tooltip"})),
    (re.compile(r"^date-picker:", re.IGNORECASE), frozenset({"date-picker"})),
    (re.compile(r"^editor:", re.IGNORECASE), frozenset({"editor"})),
)

# Granular csp.spec.ts title rules.
_CSP_TITLE_RULES: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"\bProgress bars\b"), frozenset({"dashboard-home", "layouts", "progress"})),
    (re.compile(r"\bDropzone\b|\bpicked PNG or JPEG\b"), frozenset({"dropzone"})),
    (re.compile(r"\bEditor\b"), frozenset({"editor"})),
    (re.compile(r"\bTurbo's progress bar\b"), frozenset({"turbo"})),
)

# Granular hostile-props.spec.ts recipe-specific tests; all other tests are kit-wide security checks.
_HOSTILE_PROPS_SPECIFIC: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"^FormField\b"), frozenset({"form-field"})),
    (re.compile(r"^a sidebar item\b"), frozenset({"side-nav", "sidebar"})),
    (re.compile(r"^the Calendar\b"), frozenset({"calendar"})),
    (re.compile(r"^the Chart\b"), frozenset({"chart"})),
    (re.compile(r"^the Editor\b"), frozenset({"editor"})),
    (re.compile(r"^the MarkdownEditor\b"), frozenset({"markdown-editor"})),
)

# Granular examples/pages.spec.ts layout group rules.
_LAYOUT_PAGE_RECIPES: dict[str, frozenset[str]] = {
    "app": frozenset({"dashboard-home", "layouts", "navbar", "sidebar", "side-nav"}),
    "settings": frozenset({"layouts", "section-nav", "settings-profile"}),
    "auth": frozenset({"layouts", "login"}),
    "blank": frozenset({"layouts"}),
    "error": frozenset({"layouts", "not-found"}),
}

_FIT_SUBSTRING_RULES: tuple[tuple[str, frozenset[str]], ...] = (
    ("data table pager", frozenset({"data-table", "pagination"})),
    ("the navbar keeps", frozenset({"navbar"})),
    ("stat card example", frozenset({"stat-card"})),
    ("dashboard-home example", frozenset({"dashboard-home", "stat-card"})),
    ("layout fixture's dashboard", frozenset({"dashboard-home", "layouts", "stat-card"})),
)

# Shared granular title-rule specs: (spec_path, use_joined_title, rules, default_hit_on_unmatched)
_TITLE_RULE_SPECS: dict[str, tuple[bool, tuple[tuple[re.Pattern[str], frozenset[str]], ...], bool]] = {
    "tests/e2e/motion.spec.ts": (True, _MOTION_TITLE_RULES, True),
    "tests/e2e/counts.spec.ts": (False, _COUNTS_TITLE_RULES, True),
    "tests/e2e/csp.spec.ts": (True, _CSP_TITLE_RULES, False),
    "tests/e2e/hostile-props.spec.ts": (False, _HOSTILE_PROPS_SPECIFIC, True),
}
_SPECIAL_GRANULAR_SPECS: frozenset[str] = frozenset({
    "tests/e2e/a11y.spec.ts",
    "tests/e2e/lab.value-matrix.spec.ts",
    "tests/e2e/lab.overlays.spec.ts",
    "tests/e2e/contrast.spec.ts",
    "tests/e2e/smoke.spec.ts",
    *_TITLE_RULE_SPECS,
})

_PREVIEW_TITLE_RE = re.compile(r"^([a-z0-9-]+)/")
_FIT_390_RE = re.compile(r"^the README example ([a-z0-9-]+)/")
_A11Y_PREVIEW_RE = re.compile(r"^a11y /preview/([a-z0-9-]+)/")
_A11Y_PATH_RE = re.compile(r"^a11y (/[^\s]+)")
_CONTRAST_PAGER_RE = re.compile(r"^the current page of ([a-z0-9-]+)/")
_FIXTURE_RECIPE_RE = re.compile(r"^(?:[a-z0-9-]+/)?([a-z0-9-]+)\Z")


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def dumps_strict_json(value: Any, *, compact: bool = True) -> str:
    if compact:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)


def _is_valid_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_valid_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _strip_twig_comments(source: str) -> str:
    """Deterministic fail-closed Twig scanner that removes `{# ... #}` comments while preserving strings in tags."""
    out: list[str] = []
    i = 0
    n = len(source)
    in_tag: str | None = None
    quote: str | None = None

    while i < n:
        if in_tag is None:
            if source.startswith("{#", i):
                end = source.find("#}", i + 2)
                if end == -1:
                    raise ValueError("unclosed Twig comment `{#`")
                i = end + 2
                continue
            if source.startswith("{{", i):
                in_tag = "}}"
                out.append("{{")
                i += 2
                continue
            if source.startswith("{%", i):
                in_tag = "%}"
                out.append("{%")
                i += 2
                continue
            out.append(source[i])
            i += 1
        else:
            ch = source[i]
            if quote is not None:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(source[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
                i += 1
                continue
            if source.startswith(in_tag, i):
                out.append(in_tag)
                i += 2
                in_tag = None
                continue
            out.append(ch)
            i += 1
    return "".join(out)


_JS_SIMPLE_ESCAPES: dict[str, str] = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "'": "'",
    '"': '"',
    "`": "`",
    "\\": "\\",
}


def _decode_js_escape(source: str, pos: int) -> tuple[str, int]:
    """Decode one JS string/template escape starting at `pos` (`source[pos] == '\\\\'`)."""
    n = len(source)
    if pos + 1 >= n:
        raise ValueError("unterminated JS escape sequence")
    ch = source[pos + 1]
    if ch == "\n":
        return "", pos + 2
    if ch == "\r":
        return "", pos + 3 if pos + 2 < n and source[pos + 2] == "\n" else pos + 2
    if ch in _JS_SIMPLE_ESCAPES:
        return _JS_SIMPLE_ESCAPES[ch], pos + 2
    if ch == "0":
        if pos + 2 < n and source[pos + 2].isdigit():
            raise ValueError("unsupported legacy octal JS escape")
        return "\0", pos + 2
    if ch == "x":
        hex2 = source[pos + 2 : pos + 4]
        if len(hex2) != 2 or not all(c in "0123456789abcdefABCDEF" for c in hex2):
            raise ValueError(f"malformed JS hex escape \\x{hex2}")
        return chr(int(hex2, 16)), pos + 4
    if ch == "u":
        if pos + 2 < n and source[pos + 2] == "{":
            close = source.find("}", pos + 3)
            if close == -1:
                raise ValueError("unterminated JS unicode code point escape")
            hex_cp = source[pos + 3 : close]
            if not hex_cp or not all(c in "0123456789abcdefABCDEF" for c in hex_cp):
                raise ValueError(f"malformed JS unicode escape \\u{{{hex_cp}}}")
            cp = int(hex_cp, 16)
            if cp > 0x10FFFF:
                raise ValueError(f"out-of-range JS unicode escape \\u{{{hex_cp}}}")
            return chr(cp), close + 1
        hex4 = source[pos + 2 : pos + 6]
        if len(hex4) != 4 or not all(c in "0123456789abcdefABCDEF" for c in hex4):
            raise ValueError(f"malformed JS unicode escape \\u{hex4}")
        cp = int(hex4, 16)
        next_pos = pos + 6
        if 0xD800 <= cp <= 0xDBFF and source[next_pos : next_pos + 2] == "\\u":
            low_hex = source[next_pos + 2 : next_pos + 6]
            if len(low_hex) == 4 and all(c in "0123456789abcdefABCDEF" for c in low_hex):
                low = int(low_hex, 16)
                if 0xDC00 <= low <= 0xDFFF:
                    return chr(0x10000 + ((cp - 0xD800) << 10) + (low - 0xDC00)), next_pos + 6
        return chr(cp), next_pos
    return ch, pos + 2


def _can_start_js_regex(buf: list[str], tokens: list[tuple[str, str]]) -> bool:
    tail = "".join(buf).rstrip()
    if not tail:
        if not tokens:
            return True
        prev_kind, prev_val = tokens[-1]
        if prev_kind != "code":
            return False
        tail = prev_val.rstrip()
        if not tail:
            return True
    if tail.endswith("++") or tail.endswith("--"):
        return False
    if tail[-1] in _JS_REGEX_BEFORE_PUNCT:
        return True
    word_m = re.search(r"([A-Za-z_$][A-Za-z0-9_$]*)\Z", tail)
    return bool(word_m and word_m.group(1) in _JS_REGEX_BEFORE_KEYWORDS)


def _scan_js_tokens(source: str) -> list[tuple[str, str]]:
    """Fail-closed JS lexer emitting `code`, `string`, `template_part`, and `regex` tokens while dropping comments.

    Decodes JS string/template escapes (`\\uXXXX`, `\\u{...}`, `\\xXX`) and raises `ValueError` on
    unterminated strings, templates, regexes, block comments, or malformed escapes.
    """
    tokens: list[tuple[str, str]] = []
    buf: list[str] = []
    i = 0
    n = len(source)
    template_expr_braces: list[int] = []

    def _flush_code() -> None:
        if buf:
            tokens.append(("code", "".join(buf)))
            buf.clear()

    def _scan_template(pos: int, *, interpolated_so_far: bool) -> int:
        chunk: list[str] = []
        while pos < n:
            ch = source[pos]
            if ch == "\\":
                decoded, pos = _decode_js_escape(source, pos)
                chunk.append(decoded)
                continue
            if ch == "`":
                kind = "template_part" if interpolated_so_far else "string"
                tokens.append((kind, "".join(chunk)))
                return pos + 1
            if ch == "$" and pos + 1 < n and source[pos + 1] == "{":
                tokens.append(("template_part", "".join(chunk)))
                template_expr_braces.append(0)
                return pos + 2
            chunk.append(ch)
            pos += 1
        raise ValueError("unterminated JS template literal")

    while i < n:
        ch = source[i]
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            _flush_code()
            nl = source.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            _flush_code()
            end = source.find("*/", i + 2)
            if end == -1:
                raise ValueError("unterminated JS block comment")
            i = end + 2
            continue
        if ch == "/" and _can_start_js_regex(buf, tokens):
            _flush_code()
            start = i
            i += 1
            in_class = False
            closed = False
            while i < n:
                rc = source[i]
                if rc == "\\" and i + 1 < n:
                    i += 2
                    continue
                if rc in ("\n", "\r"):
                    break
                if rc == "[":
                    in_class = True
                elif rc == "]" and in_class:
                    in_class = False
                elif rc == "/" and not in_class:
                    i += 1
                    while i < n and source[i].isalpha():
                        i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise ValueError("unterminated JS regex literal")
            tokens.append(("regex", source[start:i]))
            continue
        if ch in ("'", '"'):
            _flush_code()
            quote = ch
            i += 1
            str_buf: list[str] = []
            closed = False
            while i < n:
                c = source[i]
                if c == "\\":
                    decoded, i = _decode_js_escape(source, i)
                    str_buf.append(decoded)
                    continue
                if c in ("\n", "\r"):
                    break
                if c == quote:
                    i += 1
                    closed = True
                    break
                str_buf.append(c)
                i += 1
            if not closed:
                raise ValueError("unterminated JS string literal")
            tokens.append(("string", "".join(str_buf)))
            continue
        if ch == "`":
            _flush_code()
            i = _scan_template(i + 1, interpolated_so_far=False)
            continue
        if template_expr_braces:
            if ch == "{":
                template_expr_braces[-1] += 1
            elif ch == "}":
                if template_expr_braces[-1] == 0:
                    _flush_code()
                    template_expr_braces.pop()
                    i = _scan_template(i + 1, interpolated_so_far=True)
                    continue
                template_expr_braces[-1] -= 1
        buf.append(ch)
        i += 1

    if template_expr_braces:
        raise ValueError("unterminated JS template expression")
    _flush_code()
    return tokens


def _scan_php_tokens(source: str) -> list[tuple[str, str]]:
    """Fail-closed PHP lexer emitting `('code', text)` and `('string', content)` while dropping comments."""
    tokens: list[tuple[str, str]] = []
    buf: list[str] = []
    i = 0
    n = len(source)

    def _flush_code() -> None:
        if buf:
            tokens.append(("code", "".join(buf)))
            buf.clear()

    while i < n:
        ch = source[i]
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            _flush_code()
            nl = source.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "#" and not (i + 1 < n and source[i + 1] == "["):
            _flush_code()
            nl = source.find("\n", i + 1)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            _flush_code()
            end = source.find("*/", i + 2)
            if end == -1:
                raise ValueError("unterminated PHP block comment")
            i = end + 2
            continue
        if source.startswith("<<<", i):
            hm = re.match(r"<<<[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[ \t]*\r?\n", source[i:])
            if hm:
                _flush_code()
                label = hm.group(2)
                body_start = i + hm.end()
                end_m = re.search(rf"^[ \t]*{re.escape(label)}(?=[^A-Za-z0-9_]|\Z)", source[body_start:], re.MULTILINE)
                if not end_m:
                    raise ValueError(f"unterminated PHP heredoc `{label}`")
                tokens.append(("string", source[body_start : body_start + end_m.start()]))
                i = body_start + end_m.end()
                continue
        if ch in ("'", '"'):
            _flush_code()
            quote = ch
            i += 1
            str_buf: list[str] = []
            closed = False
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    str_buf.append(source[i + 1])
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    closed = True
                    break
                str_buf.append(c)
                i += 1
            if not closed:
                raise ValueError("unterminated PHP string literal")
            tokens.append(("string", "".join(str_buf)))
            continue
        buf.append(ch)
        i += 1

    _flush_code()
    return tokens


def _committed_path(file_path: str) -> str:
    match = _GENERATED_SPEC_RE.match(file_path)
    return f"{match.group(1)}/tests/{match.group(2)}" if match else file_path


class _FsSource:
    """Passive fail-closed read-only view over a repository working directory (never follows symlinks)."""

    def __init__(self, repo_root: Path) -> None:
        self.root = repo_root

    def list_recipes(self) -> list[str]:
        recipes: list[str] = []
        if not self.root.exists() or self.root.is_symlink() or not self.root.is_dir():
            return recipes
        with os.scandir(self.root) as entries:
            for entry in entries:
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    continue
                manifest = Path(entry.path) / "manifest.json"
                if manifest.is_symlink():
                    raise ValueError(f"symlinked manifest is not allowed: {entry.name}/manifest.json")
                if manifest.is_file():
                    recipes.append(entry.name)
        recipes.sort()
        return recipes

    def list_files(self, rel_dir: str, *, suffix: str = "") -> list[str]:
        start = self.root / rel_dir if rel_dir else self.root
        if start.is_symlink():
            raise ValueError(f"symlinked directory is not allowed: {rel_dir}")
        if not start.exists() or not start.is_dir():
            return []
        found: list[str] = []

        def _walk(cur_rel: str) -> None:
            cur_abs = self.root / cur_rel if cur_rel else self.root
            with os.scandir(cur_abs) as entries:
                for entry in entries:
                    rel = f"{cur_rel}/{entry.name}" if cur_rel else entry.name
                    if entry.is_symlink():
                        raise ValueError(f"symlink is not allowed: {rel}")
                    if entry.is_dir(follow_symlinks=False):
                        _walk(rel)
                    elif entry.is_file(follow_symlinks=False):
                        if not suffix or entry.name.endswith(suffix):
                            found.append(rel)

        _walk(rel_dir)
        found.sort()
        return found

    def read_text(self, rel_path: str, *, required: bool = False) -> str | None:
        target = self.root / rel_path
        if target.is_symlink():
            raise ValueError(f"symlink is not allowed: {rel_path}")
        if not target.exists():
            if required:
                raise ValueError(f"missing required file: {rel_path}")
            return None
        if not target.is_file():
            raise ValueError(f"not a regular file: {rel_path}")
        try:
            return target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise ValueError(f"unreadable file {rel_path}: {err}") from err


class _GitRefSource:
    """Passive fail-closed read-only view over a git commit/tree via `git ls-tree` + `git cat-file --batch`."""

    def __init__(self, repo_root: Path, ref: str) -> None:
        self.root = repo_root
        self.ref = ref
        self._blobs: dict[str, str] = {}
        self._symlinks: set[str] = set()
        self._cache: dict[str, str | Exception] = {}
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "ls-tree", "-r", "-z", ref],
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise ValueError(f"cannot inspect git ref {ref!r}: {proc.stderr.decode('utf-8', errors='replace').strip()}")
        for raw_entry in proc.stdout.split(b"\0"):
            if not raw_entry:
                continue
            meta, sep, path_bytes = raw_entry.partition(b"\t")
            if not sep:
                continue
            parts = meta.decode("ascii", errors="ignore").split()
            if len(parts) < 3:
                continue
            mode, obj_type, sha = parts[0], parts[1], parts[2]
            rel = path_bytes.decode("utf-8", errors="surrogateescape")
            if mode == "120000":
                self._symlinks.add(rel)
                continue
            if obj_type != "blob" or mode not in ("100644", "100755"):
                continue
            self._blobs[rel] = sha

    def list_recipes(self) -> list[str]:
        recipes: list[str] = []
        for rel in self._symlinks:
            head, sep, rest = rel.partition("/")
            if sep and rest == "manifest.json" and "/" not in head:
                raise ValueError(f"symlinked manifest in {self.ref}: {rel}")
        for rel in self._blobs:
            head, sep, rest = rel.partition("/")
            if sep and rest == "manifest.json" and "/" not in head:
                recipes.append(head)
        recipes.sort()
        return recipes

    def list_files(self, rel_dir: str, *, suffix: str = "") -> list[str]:
        prefix = f"{rel_dir.rstrip('/')}/" if rel_dir else ""
        for sym in self._symlinks:
            if sym == rel_dir or sym.startswith(prefix):
                raise ValueError(f"symlink in {self.ref} is not allowed: {sym}")
        found = [
            rel
            for rel in self._blobs
            if rel.startswith(prefix) and (not suffix or rel.endswith(suffix))
        ]
        found.sort()
        return found

    def _batch_load(self, paths: list[str]) -> None:
        missing = [p for p in paths if p in self._blobs and p not in self._cache]
        if not missing:
            return
        query = "".join(f"{self._blobs[p]}\n" for p in missing).encode("ascii")
        proc = subprocess.run(
            ["git", "-C", str(self.root), "cat-file", "--batch"],
            input=query,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise ValueError(f"git cat-file --batch failed for {self.ref!r}")
        data = proc.stdout
        pos = 0
        for rel in missing:
            nl = data.find(b"\n", pos)
            if nl == -1:
                self._cache[rel] = ValueError(f"truncated git cat-file output for {rel}")
                break
            header = data[pos:nl].decode("ascii", errors="ignore").split()
            pos = nl + 1
            if len(header) >= 3 and header[1] == "blob":
                size = int(header[2])
                raw = data[pos : pos + size]
                pos += size + 1
                try:
                    self._cache[rel] = raw.decode("utf-8")
                except UnicodeDecodeError as err:
                    self._cache[rel] = ValueError(f"invalid UTF-8 in {self.ref}:{rel}: {err}")
            else:
                self._cache[rel] = ValueError(f"unreadable git object {self.ref}:{rel}")

    def prefetch(self, paths: list[str]) -> None:
        self._batch_load(paths)

    def read_text(self, rel_path: str, *, required: bool = False) -> str | None:
        if rel_path in self._symlinks:
            raise ValueError(f"symlink in {self.ref} is not allowed: {rel_path}")
        if rel_path not in self._blobs:
            if required:
                raise ValueError(f"missing required file in {self.ref}: {rel_path}")
            return None
        if rel_path not in self._cache:
            self._batch_load([rel_path])
        cached = self._cache.get(rel_path)
        if isinstance(cached, Exception):
            raise cached
        return cached


def _extract_js_refs(
    *,
    recipe: str,
    rel: str,
    source: str,
    js_file_owner: Mapping[str, str],
    ctrl_owner: Mapping[str, str],
) -> set[str]:
    """Fail-closed JS safety scan: decodes escapes, resolves relative imports, and rejects dynamic imports."""
    tokens = _scan_js_tokens(source)
    refs: set[str] = set()
    rel_app_path = rel[len(recipe) + 1 :] if rel.startswith(f"{recipe}/") else rel

    for idx, (kind, value) in enumerate(tokens):
        if kind == "code":
            if "\\u" in value:
                raise ValueError(f"{rel}: unicode-escaped JS identifier/keyword is not supported")
            if _JS_DYN_EXEC_RE.search(value):
                raise ValueError(f"{rel}: dynamic JS eval/Function/require is not supported")
            for call_m in _JS_DYN_IMPORT_CALL_RE.finditer(value):
                # Only allow `import(<static-string>)` where `import(` sits right before a single static string literal.
                trailing = value[call_m.end() :]
                if trailing.strip():
                    raise ValueError(f"{rel}: dynamic JS import() with non-literal argument")
                nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
                after = tokens[idx + 2] if idx + 2 < len(tokens) else None
                if (
                    nxt is None
                    or nxt[0] != "string"
                    or after is None
                    or after[0] != "code"
                    or not after[1].lstrip().startswith((")", ","))
                ):
                    raise ValueError(f"{rel}: dynamic JS import() with non-literal argument")
            if _JS_FROM_AT_END_RE.search(value):
                nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
                if nxt is None or nxt[0] != "string":
                    raise ValueError(f"{rel}: non-literal JS module specifier after from")
            for m in _UXOR_IDENT_RE.finditer(value):
                owner = ctrl_owner.get(m.group(1))
                if owner and owner != recipe:
                    refs.add(owner)
        elif kind in ("string", "template_part"):
            if kind == "string" and idx > 0 and tokens[idx - 1][0] == "code" and _JS_IMPORT_CTX_RE.search(tokens[idx - 1][1]):
                if value.startswith(("./", "../")):
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(rel_app_path), value))
                    if target == ".." or target.startswith("../") or target.startswith("/"):
                        raise ValueError(f"{rel}: relative JS import escapes kit root: {value!r}")
                    owner = js_file_owner.get(target)
                    if owner is None:
                        raise ValueError(f"{rel}: unresolved relative JS import {value!r} ({target})")
                    if owner != recipe:
                        refs.add(owner)
            for m in _UXOR_IDENT_RE.finditer(value):
                owner = ctrl_owner.get(m.group(1))
                if owner and owner != recipe:
                    refs.add(owner)
    return refs


def _build_graph_from_source(source: _FsSource | _GitRefSource) -> dict[str, Any]:
    """Build the 2-layer reverse dependency graph.

    `manifest.json` `dependencies.recipe` is the primary authoritative code graph, augmented by a
    strictly fail-closed safety scan of Twig/JS/PHP files (including documented soft integration hooks).
    """
    recipes = source.list_recipes()
    recipe_set = set(recipes)

    recipe_templates: dict[str, list[str]] = {}
    recipe_js: dict[str, list[str]] = {}
    recipe_php: dict[str, list[str]] = {}
    all_paths: list[str] = []
    for recipe in recipes:
        all_paths.append(f"{recipe}/manifest.json")
        all_paths.append(f"{recipe}/README.md")
        tfiles = source.list_files(f"{recipe}/templates", suffix=".html.twig")
        jfiles = source.list_files(f"{recipe}/assets", suffix=".js")
        pfiles = source.list_files(f"{recipe}/src", suffix=".php")
        recipe_templates[recipe] = tfiles
        recipe_js[recipe] = jfiles
        recipe_php[recipe] = pfiles
        all_paths.extend(tfiles)
        all_paths.extend(jfiles)
        all_paths.extend(pfiles)
    if isinstance(source, _GitRefSource):
        source.prefetch(all_paths)

    # Pass 1: Build symbol -> owning recipe indices.
    comp_owner: dict[str, str] = {}
    tmpl_owner: dict[str, str] = {}
    ctrl_owner: dict[str, str] = {}
    js_file_owner: dict[str, str] = {}
    php_ns_owner: dict[str, str] = {}
    twig_fn_owner: dict[str, str] = {}

    for recipe in recipes:
        t_prefix = f"{recipe}/templates/"
        for rel in recipe_templates[recipe]:
            sub = rel[len(t_prefix) :]
            tmpl_owner[sub] = recipe
            if sub.startswith("components/") and sub.endswith(".html.twig"):
                comp_owner[sub[len("components/") : -len(".html.twig")].replace("/", ":")] = recipe

        r_prefix = f"{recipe}/"
        for rel in recipe_js[recipe]:
            app_path = rel[len(r_prefix) :]
            js_file_owner[app_path] = recipe
            base = rel.rsplit("/", 1)[-1]
            if "/controllers/" in f"/{rel}" and base.endswith("_controller.js"):
                ctrl_owner[base[: -len("_controller.js")].replace("_", "-")] = recipe

        for rel in recipe_php[recipe]:
            text = source.read_text(rel, required=True)
            assert text is not None
            prev_code = ""
            for kind, value in _scan_php_tokens(text):
                if kind == "code":
                    ns_match = _PHP_NS_DECL_RE.search(value)
                    if ns_match:
                        php_ns_owner[ns_match.group(1).strip()] = recipe
                    prev_code = value
                elif kind == "string":
                    if _PHP_TWIG_CTOR_RE.search(prev_code) and value.startswith("uxor_"):
                        twig_fn_owner[value] = recipe
                    prev_code = ""

    def _extract_twig_refs(text: str, *, where: str) -> set[str]:
        clean = _strip_twig_comments(text)
        refs: set[str] = set()
        for m in _TWIG_COMP_RE.finditer(clean):
            owner = comp_owner.get(m.group(1))
            if owner:
                refs.add(owner)
        for tag_m in _TWIG_TEMPLATE_TAG_RE.finditer(clean):
            literals = _TWIG_QUOTED_TEMPLATE_RE.findall(tag_m.group(2))
            if not literals:
                raise ValueError(f"{where}: dynamic or non-literal Twig {tag_m.group(1)} tag")
            for tmpl in literals:
                owner = tmpl_owner.get(tmpl)
                if owner:
                    refs.add(owner)
        for fn_m in _TWIG_INCLUDE_FN_RE.finditer(clean):
            literals = _TWIG_QUOTED_TEMPLATE_RE.findall(fn_m.group(1))
            if not literals:
                raise ValueError(f"{where}: dynamic or non-literal Twig include() call")
            for tmpl in literals:
                owner = tmpl_owner.get(tmpl)
                if owner:
                    refs.add(owner)
        for m in _TWIG_FN_RE.finditer(clean):
            owner = twig_fn_owner.get(m.group(1))
            if owner:
                refs.add(owner)
        for m in _DATA_CTRL_RE.finditer(clean):
            for tok in m.group(1).split():
                owner = ctrl_owner.get(tok)
                if owner:
                    refs.add(owner)
        for m in _UXOR_IDENT_RE.finditer(clean):
            owner = ctrl_owner.get(m.group(1))
            if owner:
                refs.add(owner)
        return refs

    # Pass 2: Extract directed edges: A depends on B (so editing B impacts A).
    manifest_deps: dict[str, set[str]] = {r: set() for r in recipes}
    code_deps: dict[str, set[str]] = {r: set() for r in recipes}
    readme_deps: dict[str, set[str]] = {r: set() for r in recipes}
    readme_example_recipes: set[str] = set()

    for recipe in recipes:
        raw_manifest = source.read_text(f"{recipe}/manifest.json", required=True)
        assert raw_manifest is not None
        parsed = loads_strict_json(raw_manifest)
        if not isinstance(parsed, dict):
            raise ValueError(f"invalid manifest object: {recipe}/manifest.json")
        deps_field = parsed.get("dependencies")
        declared: list[str] = []
        if isinstance(deps_field, dict):
            recipe_list = deps_field.get("recipe")
            if recipe_list is not None and not isinstance(recipe_list, list):
                raise ValueError(f"invalid dependencies.recipe list: {recipe}/manifest.json")
            if isinstance(recipe_list, list):
                for item in recipe_list:
                    if not isinstance(item, str):
                        raise ValueError(f"invalid dependencies.recipe entry: {recipe}/manifest.json")
                    declared.append(item)
        elif isinstance(deps_field, list):
            for item in deps_field:
                if not isinstance(item, str):
                    raise ValueError(f"invalid dependencies entry: {recipe}/manifest.json")
                declared.append(item)
        elif deps_field is not None:
            raise ValueError(f"invalid dependencies field: {recipe}/manifest.json")
        for dep in declared:
            if dep in recipe_set and dep != recipe:
                manifest_deps[recipe].add(dep)
                code_deps[recipe].add(dep)

        for rel in recipe_templates[recipe]:
            text = source.read_text(rel, required=True)
            assert text is not None
            refs = _extract_twig_refs(text, where=rel)
            refs.discard(recipe)
            code_deps[recipe].update(refs)

        for rel in recipe_js[recipe]:
            text = source.read_text(rel, required=True)
            assert text is not None
            code_deps[recipe].update(
                _extract_js_refs(
                    recipe=recipe,
                    rel=rel,
                    source=text,
                    js_file_owner=js_file_owner,
                    ctrl_owner=ctrl_owner,
                )
            )

        for rel in recipe_php[recipe]:
            text = source.read_text(rel, required=True)
            assert text is not None
            for kind, value in _scan_php_tokens(text):
                if kind == "code":
                    for m in _PHP_NS_REF_RE.finditer(value):
                        owner = php_ns_owner.get(m.group(1))
                        if owner and owner != recipe:
                            code_deps[recipe].add(owner)
                elif kind == "string" and _PHP_TEMPLATE_STR_RE.match(value):
                    owner = tmpl_owner.get(value)
                    if owner and owner != recipe:
                        code_deps[recipe].add(owner)

        readme_text = source.read_text(f"{recipe}/README.md")
        if readme_text is not None:
            for match in _EXAMPLE_FENCE_RE.finditer(readme_text):
                options = loads_strict_json(match.group(2))
                if not isinstance(options, dict):
                    raise ValueError(f"{recipe}/README.md: example fence options must be a JSON object")
                readme_example_recipes.add(recipe)
                refs = _extract_twig_refs(match.group(3), where=f"{recipe}/README.md")
                refs.discard(recipe)
                readme_deps[recipe].update(refs)

    rev_code: dict[str, set[str]] = {r: set() for r in recipes}
    for recipe, deps in code_deps.items():
        for dep in deps:
            rev_code[dep].add(recipe)

    rev_readme: dict[str, set[str]] = {r: set() for r in recipes}
    for recipe, deps in readme_deps.items():
        for dep in deps:
            rev_readme[dep].add(recipe)

    return {
        "recipes": recipes,
        "manifest_deps": {r: sorted(v) for r, v in manifest_deps.items()},
        "code_deps": {r: sorted(v) for r, v in code_deps.items()},
        "readme_deps": {r: sorted(v) for r, v in readme_deps.items()},
        "rev_code": {r: sorted(v) for r, v in rev_code.items()},
        "rev_readme": {r: sorted(v) for r, v in rev_readme.items()},
        "readme_example_recipes": sorted(readme_example_recipes),
        "ctrl_owner": ctrl_owner,
    }


def build_dependency_graph(repo_root: str | os.PathLike[str], *, git_ref: str | None = None) -> dict[str, Any]:
    """Build the 2-layer reverse dependency graph across all top-level recipes."""
    root = Path(repo_root)
    source: _FsSource | _GitRefSource = _GitRefSource(root, git_ref) if git_ref else _FsSource(root)
    return _build_graph_from_source(source)


def _merge_graphs(head_graph: dict[str, Any], base_graph: dict[str, Any]) -> dict[str, Any]:
    recipes = sorted(set(head_graph["recipes"]) | set(base_graph["recipes"]))

    def _union_map(key: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for r in recipes:
            merged = set(head_graph[key].get(r, ())) | set(base_graph[key].get(r, ()))
            out[r] = sorted(merged)
        return out

    ctrl_owner = {**base_graph["ctrl_owner"], **head_graph["ctrl_owner"]}
    return {
        "recipes": recipes,
        "manifest_deps": _union_map("manifest_deps"),
        "code_deps": _union_map("code_deps"),
        "readme_deps": _union_map("readme_deps"),
        "rev_code": _union_map("rev_code"),
        "rev_readme": _union_map("rev_readme"),
        "readme_example_recipes": sorted(
            set(head_graph["readme_example_recipes"]) | set(base_graph["readme_example_recipes"])
        ),
        "head_readme_example_recipes": head_graph["readme_example_recipes"],
        "ctrl_owner": ctrl_owner,
    }


def compute_impact(graph: Mapping[str, Any], seeds: list[str] | set[str]) -> tuple[list[str], list[str]]:
    """Return (code_closure, preview_recipes) for changed recipes.

    Layer 1 (`code_closure`): reflexive transitive closure along reverse code edges.
    Layer 2 (`preview_recipes`): `code_closure` union 1-hop README preview consumers
    of any recipe in `code_closure` (never traversed transitively through READMEs).
    """
    rev_code: Mapping[str, list[str]] = graph["rev_code"]
    rev_readme: Mapping[str, list[str]] = graph["rev_readme"]
    known = set(graph["recipes"])

    closure: set[str] = {r for r in seeds if r in known}
    stack = list(closure)
    while stack:
        current = stack.pop()
        for dependent in rev_code.get(current, ()):
            if dependent not in closure:
                closure.add(dependent)
                stack.append(dependent)

    preview: set[str] = set(closure)
    for impacted in closure:
        preview.update(rev_readme.get(impacted, ()))

    return sorted(closure), sorted(preview)


def _extract_shell_commands(path: str, text: str) -> list[str]:
    """Extract logical non-comment shell lines while skipping heredoc bodies and joining `\\` continuations."""
    lines = text.splitlines()
    logical: list[str] = []
    i = 0
    n = len(lines)
    in_heredoc: str | None = None
    in_single_quote = False

    def _toggle_single_quote(segment: str, state: bool) -> bool:
        j = 0
        while j < len(segment):
            ch = segment[j]
            if not state and ch == "\\" and j + 1 < len(segment):
                j += 2
                continue
            if not state and ch == "#":
                break
            if ch == "'":
                state = not state
            j += 1
        return state

    while i < n:
        raw = lines[i]
        i += 1
        if in_heredoc is not None:
            if raw.strip() == in_heredoc:
                in_heredoc = None
            continue
        if in_single_quote:
            in_single_quote = _toggle_single_quote(raw, in_single_quote)
            continue
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        buf = raw
        while buf.endswith("\\") and i < n:
            buf = buf[:-1] + " " + lines[i].lstrip()
            i += 1
        hd_m = _SHELL_HEREDOC_RE.search(buf)
        if hd_m:
            in_heredoc = hd_m.group(2)
        in_single_quote = _toggle_single_quote(buf, False)
        if not in_single_quote:
            logical.append(buf.strip())
    return logical


def _split_shell_simple_commands(line: str) -> list[list[str]]:
    """Tokenize a shell line into simple commands split on `;`, `&&`, `||`, `|`, `{`, `}` (fail-closed on syntax error)."""
    lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    lexer.commenters = "#"
    raw_tokens = list(lexer)
    commands: list[list[str]] = []
    cur: list[str] = []
    for tok in raw_tokens:
        if tok in (";", "&&", "||", "|", "&", "{", "}", "then", "do", "else", "fi", "done"):
            if cur:
                commands.append(cur)
                cur = []
        else:
            cur.append(tok)
    if cur:
        commands.append(cur)
    return commands


def _fresh_install_closure_from_source(
    source: _FsSource | _GitRefSource,
    graph: Mapping[str, Any],
) -> set[str]:
    """Strictly fail-closed parser extracting every recipe installed by fresh-install.sh,
    docker-install.sh, and install-scenario.sh, plus its transitive recipe dependencies.

    Raises `ValueError` on any missing/unreadable script or unrecognized command/variable/syntax
    so callers fail closed (`skip_fresh_install = False`).
    """
    recipe_set = set(graph["recipes"])
    roots: set[str] = set()

    scripts: dict[str, str] = {}
    for rel in (
        "tools/tests/install-scenario.sh",
        "tools/tests/fresh-install.sh",
        "tools/tests/docker-install.sh",
    ):
        content = source.read_text(rel)
        if not content:
            raise ValueError(f"missing or empty fresh-install script: {rel}")
        scripts[rel] = content

    for path, content in scripts.items():
        is_scenario = path == "tools/tests/install-scenario.sh"
        for line in _extract_shell_commands(path, content):
            # Reject shell command substitution or backticks inside recipe-declaration lines.
            assign_m = _SHELL_INSTALL_RECIPES_ASSIGN_RE.match(line)
            if assign_m is not None:
                if not is_scenario:
                    raise ValueError(f"{path}: unexpected install_recipes assignment outside install-scenario.sh")
                inner = assign_m.group(1)
                if _SHELL_CONTROL_OP_RE.search(inner):
                    raise ValueError(f"{path}: shell metacharacter inside install_recipes=(...)")
                items = shlex.split(inner, comments=True)
                if not items:
                    raise ValueError(f"{path}: empty install_recipes=(...)")
                for item in items:
                    if not _RECIPE_SLUG_RE.match(item) or item not in recipe_set:
                        raise ValueError(f"{path}: unrecognized install_recipes entry {item!r}")
                    roots.add(item)
                continue

            if "install_recipes" in line:
                # Only allow the exact fallback expansion inside install_kit_recipes() in install-scenario.sh.
                if is_scenario and line == 'if [ "$#" -eq 0 ]; then set -- "${install_recipes[@]}"; fi':
                    continue
                raise ValueError(f"{path}: unrecognized install_recipes usage: {line}")

            if line in ("install_kit_recipes() {", "verify_one_standalone_recipe() {", "verify_standalone_recipes() {"):
                if not is_scenario:
                    raise ValueError(f"{path}: unexpected helper definition: {line}")
                continue

            # Only parse shell commands relevant to control flow, sourcing, eval, or recipe installs.
            if not any(
                kw in line
                for kw in ("eval", "source", ". ", "ux:install", "install_kit_recipes", "verify_one_standalone_recipe")
            ):
                continue

            for cmd in _split_shell_simple_commands(line):
                if not cmd:
                    continue
                head = cmd[0]
                if head == "eval":
                    raise ValueError(f"{path}: unrecognized eval command")
                if head in ("source", "."):
                    if is_scenario or len(cmd) != 2 or not _SHELL_ALLOWED_SOURCE_RE.match(cmd[1]):
                        raise ValueError(f"{path}: unrecognized sourced script: {' '.join(cmd)}")
                    continue
                if "ux:install" in cmd:
                    allowed_helper = is_scenario and (
                        (len(cmd) >= 3 and cmd[0] == "app_console" and cmd[1] == "ux:install" and cmd[2] == "$recipe")
                        or (
                            len(cmd) >= 4
                            and cmd[0] == "$php_bin"
                            and cmd[1] == "bin/console"
                            and cmd[2] == "ux:install"
                            and cmd[3] == "$recipe"
                        )
                    )
                    if not allowed_helper:
                        raise ValueError(f"{path}: unrecognized ux:install invocation: {' '.join(cmd)}")
                    continue
                if head == "install_kit_recipes":
                    if len(cmd) < 3:
                        raise ValueError(f"{path}: malformed install_kit_recipes call: {' '.join(cmd)}")
                    for extra in cmd[3:]:
                        if not _RECIPE_SLUG_RE.match(extra) or extra not in recipe_set:
                            raise ValueError(f"{path}: unrecognized install_kit_recipes recipe {extra!r}")
                        roots.add(extra)
                    continue
                if head == "verify_one_standalone_recipe":
                    if len(cmd) < 5:
                        raise ValueError(f"{path}: malformed verify_one_standalone_recipe call: {' '.join(cmd)}")
                    recipe_arg = cmd[4]
                    if not _RECIPE_SLUG_RE.match(recipe_arg) or recipe_arg not in recipe_set:
                        raise ValueError(f"{path}: unrecognized standalone recipe {recipe_arg!r}")
                    roots.add(recipe_arg)
                    continue

    if not roots:
        raise ValueError("no recipes extracted from fresh-install scripts")

    # Downward transitive closure across both manifest and safety-scan code dependencies (fail-closed superset).
    deps_map: Mapping[str, list[str]] = graph["code_deps"]
    installed: set[str] = set(roots)
    stack = list(roots)
    while stack:
        current = stack.pop()
        for dep in deps_map.get(current, ()):
            if dep not in installed:
                installed.add(dep)
                stack.append(dep)
    return installed


def compute_fresh_install_closure(
    repo_root: str | os.PathLike[str],
    *,
    graph: Mapping[str, Any] | None = None,
    git_ref: str | None = None,
) -> list[str]:
    """Sorted list of every recipe in the transitive fresh-install closure."""
    root = Path(repo_root)
    source: _FsSource | _GitRefSource = _GitRefSource(root, git_ref) if git_ref else _FsSource(root)
    resolved_graph = graph if graph is not None else _build_graph_from_source(source)
    return sorted(_fresh_install_closure_from_source(source, resolved_graph))


def parse_name_status(text: str) -> list[tuple[str, list[str]]] | None:
    """Parse `git diff --name-status` output into `(status_letter, [paths...])` records.

    Returns None on any unparseable line so callers fail closed.
    """
    entries: list[tuple[str, list[str]]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = raw_line.split("\t")
        if len(parts) < 2:
            return None
        code = parts[0].strip()
        if not code or code[0] not in ("A", "C", "D", "M", "R", "T", "U"):
            return None
        paths = [p.strip() for p in parts[1:] if p.strip()]
        if not paths:
            return None
        entries.append((code[0], paths))
    return entries


def _is_structural_path(path: str, known_recipes: set[str]) -> bool:
    if path == "manifest.json" or path.endswith("/manifest.json"):
        return True
    if path.endswith(".spec.ts"):
        return True
    if _RECIPE_SCREENSHOT_RE.match(path) or _LAYOUT_SCREENSHOT_RE.match(path) or _E2E_SNAPSHOT_RE.match(path):
        return True
    head, sep, _ = path.partition("/")
    if sep and head not in known_recipes:
        return True
    return False


def _evaluate_fresh_install_skip(
    *,
    entries: list[tuple[str, list[str]]],
    full_suite: bool,
    recipes_changed_structure: bool,
    common_recipes: set[str],
    fresh_closure: set[str],
    fresh_closure_error: str = "",
) -> tuple[bool, str]:
    if full_suite:
        return False, "full suite required"
    if not entries:
        return False, "no changed files provided"
    if recipes_changed_structure:
        return False, "recipe directory set changed"
    if fresh_closure_error:
        return False, f"fresh-install closure failed closed ({fresh_closure_error})"
    if not fresh_closure:
        return False, "could not compute fresh-install closure"

    touched_recipes: set[str] = set()
    for status, paths in entries:
        if status != "M":
            return False, f"non-modification git status ({status}) requires fresh-install"
        for path in paths:
            if _RECIPE_README_RE.match(path):
                return False, f"README change ({path}) requires fresh-install"
            if path == "manifest.json" or path.endswith("/manifest.json"):
                return False, f"manifest change ({path}) requires fresh-install"
            match = _RECIPE_NON_MANIFEST_CODE_RE.match(path)
            if not match:
                return False, f"non-recipe path ({path}) requires fresh-install"
            recipe = match.group(1)
            if recipe not in common_recipes:
                return False, f"unknown or newly added recipe ({recipe}) requires fresh-install"
            if recipe in fresh_closure:
                return False, f"recipe '{recipe}' is inside the fresh-install transitive closure"
            touched_recipes.add(recipe)

    if not touched_recipes:
        return False, "no localized recipe edits found"
    ordered = ", ".join(sorted(touched_recipes))
    return True, f"only uninstalled recipe implementation/test files changed ({ordered})"


def _build_dynamic_spec_map(
    repo_root: Path,
    recipes: set[str],
    ctrl_owner: Mapping[str, str],
) -> dict[str, frozenset[str]]:
    """Scan tests/e2e/*.spec.ts and <recipe>/tests/*.spec.ts for cross-recipe references."""
    dynamic: dict[str, set[str]] = {}

    def _scan_text(text: str) -> set[str]:
        found: set[str] = set()
        for m in re.finditer(r"""previewUrl\(\s*['"]([a-z0-9-]+)['"]""", text):
            if m.group(1) in recipes:
                found.add(m.group(1))
        for m in re.finditer(r"""/preview/([a-z0-9-]+)/""", text):
            if m.group(1) in recipes:
                found.add(m.group(1))
        for m in re.finditer(r"""gotoExample\(\s*['"](?:[a-z0-9-]+/)?([a-z0-9-]+)/""", text):
            if m.group(1) in recipes:
                found.add(m.group(1))
        for m in _UXOR_IDENT_RE.finditer(text):
            owner = ctrl_owner.get(m.group(1))
            if owner:
                found.add(owner)
        return found

    e2e_dir = repo_root / "tests" / "e2e"
    if e2e_dir.is_symlink():
        raise ValueError("symlinked tests/e2e directory is not allowed")
    if e2e_dir.is_dir():
        with os.scandir(e2e_dir) as entries:
            for entry in entries:
                if not entry.name.endswith(".spec.ts") or entry.name.startswith("release."):
                    continue
                rel = f"tests/e2e/{entry.name}"
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    raise ValueError(f"symlinked or non-regular spec is not allowed: {rel}")
                try:
                    text = Path(entry.path).read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as err:
                    raise ValueError(f"unreadable spec {rel}: {err}") from err
                refs = _scan_text(text)
                stem = entry.name[: -len(".spec.ts")]
                if stem in recipes:
                    refs.add(stem)
                elif stem.startswith("lab.") and stem[4:] in recipes:
                    refs.add(stem[4:])
                dynamic[rel] = refs

    for recipe in sorted(recipes):
        tests_dir = repo_root / recipe / "tests"
        if tests_dir.is_symlink():
            raise ValueError(f"symlinked recipe tests directory is not allowed: {recipe}/tests")
        if not tests_dir.is_dir():
            continue
        with os.scandir(tests_dir) as entries:
            for entry in entries:
                if not entry.name.endswith(".spec.ts"):
                    continue
                rel = f"{recipe}/tests/{entry.name}"
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    raise ValueError(f"symlinked or non-regular recipe spec is not allowed: {rel}")
                gen_rel = f"tests/e2e/examples/recipes/{recipe}.{entry.name}"
                refs = {recipe}
                try:
                    refs.update(_scan_text(Path(entry.path).read_text(encoding="utf-8")))
                except (OSError, UnicodeDecodeError) as err:
                    raise ValueError(f"unreadable recipe spec {rel}: {err}") from err
                dynamic[gen_rel] = refs
                dynamic[rel] = refs

    return {k: frozenset(v) for k, v in dynamic.items()}


def _match_test(
    *,
    loads: str,
    spec_file: str,
    title_path: list[str],
    scope: Mapping[str, Any],
    dynamic_spec_map: Mapping[str, frozenset[str]],
) -> tuple[bool, set[str], set[str]]:
    """Determine whether one Playwright test matches a targeted scope.

    Returns `(matched, matched_recipes, matched_direct_specs)`.
    """
    changed_recipes = set(scope.get("changed_recipes") or ())
    code_closure = set(scope.get("code_closure") or ())
    preview_recipes = set(scope.get("preview_recipes") or ())
    readme_only = set(scope.get("readme_only_recipes") or ())
    screenshot_recipes = set(scope.get("screenshot_recipes") or ())
    direct_specs = set(scope.get("direct_specs") or ())
    direct_specs_committed = {_committed_path(s) for s in direct_specs}
    include_baselines = bool(scope.get("include_baselines"))

    target_preview = preview_recipes | readme_only | screenshot_recipes
    target_recipe_specs = code_closure | readme_only | screenshot_recipes
    has_code_changes = bool(changed_recipes)
    joined_title = " › ".join(title_path)
    leaf_title = title_path[-1] if title_path else ""
    top_title = title_path[0] if title_path else ""

    matched_recipes: set[str] = set()
    matched_specs: set[str] = set()
    committed_loads = _committed_path(loads)
    committed_spec = _committed_path(spec_file)

    # 1. Direct spec match (highest priority: matches every test in directly edited specs).
    for candidate in (loads, spec_file, committed_loads, committed_spec):
        if candidate in direct_specs or candidate in direct_specs_committed:
            matched_specs.add(candidate)
    if matched_specs:
        # Also credit recipe if this is a recipe spec or fixtures.ts testState() helper test.
        gen_m = _GENERATED_SPEC_RE.match(loads)
        if gen_m:
            matched_recipes.add(gen_m.group(1))
        if spec_file == "tests/e2e/examples/fixtures.ts" and top_title:
            fm = _FIXTURE_RECIPE_RE.match(top_title)
            if fm:
                matched_recipes.add(fm.group(1))
        return True, matched_recipes, matched_specs

    # 2. examples.spec.ts: `<recipe>/<id> <theme>`
    if spec_file == "tests/e2e/examples/examples.spec.ts" or loads == "tests/e2e/examples/examples.spec.ts":
        m = _PREVIEW_TITLE_RE.match(leaf_title)
        if m and m.group(1) in target_preview:
            return True, {m.group(1)}, set()
        return False, set(), set()

    # 3. fit.spec.ts: 390px examples + 320px/tablet stat-card checks
    if spec_file == "tests/e2e/examples/fit.spec.ts" or loads == "tests/e2e/examples/fit.spec.ts":
        m = _FIT_390_RE.match(leaf_title)
        if m:
            return (True, {m.group(1)}, set()) if m.group(1) in target_preview else (False, set(), set())
        for needle, mapped in _FIT_SUBSTRING_RULES:
            if needle in leaf_title:
                hit = mapped & target_preview
                return (bool(hit), hit, set())
        return (has_code_changes, set(), set())

    # 4. examples/baselines.spec.ts (0.3s sanity check on orphaned screenshots)
    if spec_file == "tests/e2e/examples/baselines.spec.ts" or loads == "tests/e2e/examples/baselines.spec.ts":
        if include_baselines:
            return True, set(), set()
        return False, set(), set()

    # 5. examples/pages.spec.ts
    if spec_file == "tests/e2e/examples/pages.spec.ts" or loads == "tests/e2e/examples/pages.spec.ts":
        if not has_code_changes:
            return False, set(), set()
        layout_name = title_path[1] if len(title_path) >= 2 else ""
        recipes_for_layout = _LAYOUT_PAGE_RECIPES.get(layout_name)
        if recipes_for_layout is None:
            return True, set(), set()
        hit = recipes_for_layout & code_closure
        return (bool(hit), hit, set())

    # 6. Generated recipe specs (`tests/e2e/examples/recipes/<recipe>.<name>.spec.ts`)
    #    and helper-declared `testState()` tests in `tests/e2e/examples/fixtures.ts`.
    gen_match = _GENERATED_SPEC_RE.match(loads) or _GENERATED_SPEC_RE.match(spec_file)
    if gen_match:
        owner_recipe = gen_match.group(1)
        spec_targets = set(dynamic_spec_map.get(loads, ())) | {owner_recipe}
        hit = spec_targets & target_recipe_specs
        if hit:
            return True, hit, set()
        return False, set(), set()

    if spec_file == "tests/e2e/examples/fixtures.ts":
        fm = _FIXTURE_RECIPE_RE.match(top_title)
        if fm:
            recipe = fm.group(1)
            if recipe in target_recipe_specs:
                return True, {recipe}, set()
            # Timing keys omit the loader file (loads == spec_file == fixtures.ts); credit direct recipe specs.
            if loads == spec_file:
                matching_direct = {
                    s
                    for s in direct_specs
                    if (gm := _GENERATED_SPEC_RE.match(s)) is not None and gm.group(1) == recipe
                }
                if matching_direct:
                    return True, {recipe}, matching_direct
        return False, set(), set()

    # Also support committed `<recipe>/tests/<name>.spec.ts` keys (used in shard-timings.json!).
    rec_spec_m = _RECIPE_SPEC_RE.match(spec_file)
    if rec_spec_m:
        owner_recipe = rec_spec_m.group(1)
        spec_targets = set(dynamic_spec_map.get(spec_file, ())) | {owner_recipe}
        hit = spec_targets & target_recipe_specs
        if hit:
            return True, hit, set()
        return False, set(), set()

    # 7. a11y.spec.ts: `/preview/<recipe>/...` + `/lab/...` + `/forms...`
    if spec_file == "tests/e2e/a11y.spec.ts" or loads == "tests/e2e/a11y.spec.ts":
        pm = _A11Y_PREVIEW_RE.match(leaf_title)
        if pm:
            if pm.group(1) in target_preview:
                return True, {pm.group(1)}, set()
            return False, set(), set()
        if not has_code_changes:
            return False, set(), set()
        am = _A11Y_PATH_RE.match(leaf_title)
        if am:
            url_path = am.group(1)
            if url_path == "/lab":
                return False, set(), set()
            for prefix, mapped in _A11Y_URL_RULES:
                if url_path == prefix or url_path.startswith(prefix + "/") or url_path.startswith(prefix + "?") or (
                    prefix.endswith("-") and url_path.startswith(prefix)
                ):
                    hit = mapped & code_closure
                    return (bool(hit), hit, set())
            # Unrecognized /lab/ URL: fail closed when code changed.
            return True, set(), set()
        return False, set(), set()

    # 8. lab.value-matrix.spec.ts: match by widget describe group
    if spec_file == "tests/e2e/lab.value-matrix.spec.ts" or loads == "tests/e2e/lab.value-matrix.spec.ts":
        if not has_code_changes:
            return False, set(), set()
        if top_title == _VALUE_MATRIX_META_TITLE or leaf_title == _VALUE_MATRIX_META_TITLE:
            hit = _VALUE_MATRIX_ALL_RECIPES & code_closure
            return (bool(hit), hit, set())
        group_recipes = VALUE_MATRIX_GROUPS.get(top_title)
        if group_recipes is not None:
            hit = group_recipes & code_closure
            return (bool(hit), hit, set())
        # Fallback for any newly added describe group: match recipe slug mention, else fail closed if unknown.
        lower = top_title.lower()
        inferred = {r for r in code_closure if r in lower or r.replace("-", " ") in lower}
        if inferred:
            return True, inferred, set()
        return False, set(), set()

    # 9. lab.overlays.spec.ts: top-level describe is drawer | dropdown | modal
    if spec_file == "tests/e2e/lab.overlays.spec.ts" or loads == "tests/e2e/lab.overlays.spec.ts":
        if not has_code_changes:
            return False, set(), set()
        if top_title in _OVERLAY_RECIPES:
            if top_title in code_closure:
                return True, {top_title}, set()
            return False, set(), set()
        return True, set(), set()

    # 10-14. Granular title-rule specs (motion, counts, csp, hostile-props)
    rule_spec = spec_file if spec_file in _TITLE_RULE_SPECS else (loads if loads in _TITLE_RULE_SPECS else None)
    if rule_spec is not None:
        if not has_code_changes:
            return False, set(), set()
        if rule_spec == "tests/e2e/counts.spec.ts" and leaf_title.startswith("measure:"):
            return False, set(), set()
        use_joined, rules, default_hit = _TITLE_RULE_SPECS[rule_spec]
        subject = joined_title if use_joined else leaf_title
        for pat, mapped in rules:
            if pat.search(subject):
                hit = mapped & code_closure
                return (bool(hit), hit, set())
        return (default_hit, set(), set())

    # 12. contrast.spec.ts
    if spec_file == "tests/e2e/contrast.spec.ts" or loads == "tests/e2e/contrast.spec.ts":
        cm = _CONTRAST_PAGER_RE.match(leaf_title)
        if cm:
            return (True, {cm.group(1)}, set()) if cm.group(1) in target_preview else (False, set(), set())
        if "--uxor-brand" in leaf_title and "alert" in target_preview:
            return True, {"alert"}, set()
        return False, set(), set()

    # 15. smoke.spec.ts: always included as lightweight sanity check when recipe code changed,
    #     or when a readme-only recipe has no preview examples and no dedicated spec.
    if spec_file == "tests/e2e/smoke.spec.ts" or loads == "tests/e2e/smoke.spec.ts":
        if has_code_changes or bool(scope.get("include_smoke")):
            return True, set(), set()
        return False, set(), set()

    # 16. Dedicated top-level tests/e2e/*.spec.ts files (static map + dynamic scan).
    if loads in SPEC_RECIPES or spec_file in SPEC_RECIPES:
        key = loads if loads in SPEC_RECIPES else spec_file
        mapped = set(SPEC_RECIPES[key]) | set(dynamic_spec_map.get(key, ()))
        # Match against code_closure (and also readme_only recipes that have no README preview examples).
        non_example_readme = readme_only - set(scope.get("readme_example_recipes") or ())
        hit = mapped & (code_closure | non_example_readme)
        return (bool(hit), hit, set())

    if loads in dynamic_spec_map or spec_file in dynamic_spec_map:
        key = loads if loads in dynamic_spec_map else spec_file
        mapped = dynamic_spec_map[key]
        if not mapped:
            # Unknown spec with no detected recipe references: fail closed on code changes.
            return (has_code_changes, set(), set())
        non_example_readme = readme_only - set(scope.get("readme_example_recipes") or ())
        hit = mapped & (code_closure | non_example_readme)
        return (bool(hit), hit, set())

    # Completely unknown spec file: fail closed when code changed.
    return (has_code_changes, set(), set())


def _parse_timing_key(key: str) -> tuple[str, str, list[str]] | None:
    if not key.startswith("["):
        return None
    end_proj = key.find("] › ")
    if end_proj == -1:
        return None
    project = key[1:end_proj]
    rest = key[end_proj + 4 :]
    parts = rest.split(" › ")
    if len(parts) < 2:
        return None
    return project, parts[0], parts[1:]


def _estimate_targeted_runtime(
    *,
    scope: Mapping[str, Any],
    timings_data: Mapping[str, Any],
    dynamic_spec_map: Mapping[str, frozenset[str]],
    repo_root: Path,
) -> tuple[float, int]:
    tests_map = timings_data.get("tests")
    if not isinstance(tests_map, Mapping):
        raise ValueError("timings missing tests mapping")

    total_ms = 0.0
    matched_count = 0
    matched_direct: set[str] = set()
    for key, ms in tests_map.items():
        if not _is_valid_number(ms) or ms < 0:
            continue
        parsed = _parse_timing_key(key)
        if parsed is None:
            continue
        project, file_path, title_path = parsed
        if project not in ("smoke", "examples"):
            continue
        matched, _, hit_specs = _match_test(
            loads=file_path,
            spec_file=file_path,
            title_path=title_path,
            scope=scope,
            dynamic_spec_map=dynamic_spec_map,
        )
        if matched:
            total_ms += float(ms)
            matched_count += 1
            matched_direct.update(hit_specs)

    # Account for untimed existing direct spec files (e.g. specs added after the last timings refresh).
    for spec in scope.get("direct_specs") or ():
        committed = _committed_path(spec)
        if spec in matched_direct or committed in matched_direct:
            continue
        candidate_path = repo_root / committed
        if candidate_path.is_file() and not candidate_path.is_symlink():
            try:
                text = candidate_path.read_text(encoding="utf-8")
                est_tests = max(1, len(re.findall(r"\b(?:test|testState)\s*\(", text)))
            except (OSError, UnicodeDecodeError):
                est_tests = 1
            matched_count += est_tests
            total_ms += est_tests * DEFAULT_UNTIMED_MS

    return round(total_ms / 1000.0, 1), matched_count


def _shards_for_seconds(seconds: float) -> int | None:
    for limit_s, shards in SHARD_THRESHOLDS_S:
        if seconds <= limit_s:
            return shards
    return None


def _full_scope(
    *,
    default_shards: int,
    reason: str,
    skip_fresh_install: bool = False,
    fresh_install_reason: str | None = None,
) -> dict[str, Any]:
    return {
        "mode": "full",
        "shards": default_shards,
        "estimated_seconds": None,
        "estimated_tests": None,
        "reason": reason,
        "changed_recipes": [],
        "changed_recipe_closures": {},
        "code_closure": [],
        "preview_recipes": [],
        "readme_only_recipes": [],
        "readme_example_recipes": [],
        "screenshot_recipes": [],
        "direct_specs": [],
        "include_baselines": False,
        "include_smoke": False,
        "skip_fresh_install": skip_fresh_install,
        "fresh_install_reason": reason if fresh_install_reason is None else fresh_install_reason,
    }


def _classify_paths_with_ci_changes(
    *,
    root: Path,
    base_source: _GitRefSource | None,
    head_source: _FsSource,
    paths: list[str],
) -> dict[str, dict[str, bool]] | None:
    """Classify each path via the trusted `tools/ci-changes.sh` port.

    Uses `base_source` (the trusted comparison base) whenever `base_ref` is given, never candidate PR code.
    Returns `{path: {"test-host": bool, "fresh-install": bool}}` or `None` on any error (fail closed).
    """
    unique_paths = sorted(set(paths))
    if not unique_paths:
        return {}
    if any("\0" in p or "\n" in p or "\r" in p for p in unique_paths):
        return None
    classifier_source = base_source if base_source is not None else head_source
    try:
        script_text = classifier_source.read_text("tools/ci-changes.sh")
    except ValueError:
        return None
    if not script_text:
        return None

    clean_env = {k: v for k, v in os.environ.items() if k not in ("BASH_ENV", "ENV")}
    with tempfile.TemporaryDirectory(prefix="uxor-scope-cls-") as tmp:
        script_path = Path(tmp) / "ci-changes.sh"
        script_path.write_text(script_text, encoding="utf-8")
        os.chmod(script_path, 0o500)
        runner = (
            'script="$1"\n'
            'while IFS= read -r -d "" path; do\n'
            '  out=$(printf "%s\\n" "$path" | bash --noprofile --norc "$script") || exit 1\n'
            '  th=$(printf "%s\\n" "$out" | awk -F= \'$1=="test-host"{print $2; exit}\')\n'
            '  fi_val=$(printf "%s\\n" "$out" | awk -F= \'$1=="fresh-install"{print $2; exit}\')\n'
            '  printf "%s\\t%s\\t%s\\0" "$path" "$th" "$fi_val"\n'
            'done\n'
        )
        payload = ("\0".join(unique_paths) + "\0").encode("utf-8")
        try:
            proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-euo", "pipefail", "-c", runner, "_", str(script_path)],
                cwd=root,
                env=clean_env,
                input=payload,
                capture_output=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0:
            return None

        result: dict[str, dict[str, bool]] = {}
        for rec in proc.stdout.split(b"\0"):
            if not rec:
                continue
            try:
                decoded = rec.decode("utf-8")
            except UnicodeDecodeError:
                return None
            parts = decoded.split("\t")
            if len(parts) != 3:
                return None
            p, th_val, fi_val = parts
            if th_val not in ("true", "false") or fi_val not in ("true", "false"):
                return None
            result[p] = {"test-host": th_val == "true", "fresh-install": fi_val == "true"}
        if set(result.keys()) != set(unique_paths):
            return None
        return result


def compute_scope(
    *,
    repo_root: str | os.PathLike[str],
    entries: list[tuple[str, list[str]]] | None,
    base_ref: str | None = None,
    timings_path: str | os.PathLike[str] | None = None,
    default_shards: int = DEFAULT_SHARDS,
    full_suite: bool = False,
    full_reason: str = "",
) -> dict[str, Any]:
    """Compute targeted vs full browser test scope and feature-branch fresh-install closure skip."""
    if not _is_valid_int(default_shards) or default_shards < 1 or default_shards > 20:
        raise ValueError(f"default_shards must be an integer 1-20, got {default_shards}")

    root = Path(repo_root)
    if full_suite:
        return _full_scope(default_shards=default_shards, reason=full_reason or "full suite required")
    if entries is None:
        return _full_scope(default_shards=default_shards, reason="changed file status could not be parsed")
    if not entries:
        return _full_scope(default_shards=default_shards, reason="no changed files provided")

    # Build dependency graph (union of HEAD and base_ref when base_ref is provided).
    fresh_closure: set[str] = set()
    fresh_closure_error = ""
    try:
        head_source = _FsSource(root)
        head_graph = _build_graph_from_source(head_source)
        head_recipes = set(head_graph["recipes"])
        head_example_recipes = set(head_graph["readme_example_recipes"])
        base_source = _GitRefSource(root, base_ref) if base_ref else None
        base_graph = _build_graph_from_source(base_source) if base_source is not None else None
        if base_graph is not None:
            base_recipes = set(base_graph["recipes"])
            graph = _merge_graphs(head_graph, base_graph)
            common_recipes = head_recipes & base_recipes
            recipes_changed_structure = head_recipes != base_recipes
        else:
            graph, common_recipes, recipes_changed_structure = head_graph, head_recipes, False
    except Exception as error:  # noqa: BLE001
        return _full_scope(default_shards=default_shards, reason=f"failed to build dependency graph ({error})")

    try:
        fresh_closure = _fresh_install_closure_from_source(head_source, head_graph)
        if base_source is not None and base_graph is not None:
            fresh_closure |= _fresh_install_closure_from_source(base_source, base_graph)
    except Exception as error:  # noqa: BLE001
        fresh_closure = set()
        fresh_closure_error = str(error)

    known_recipes = set(graph["recipes"])
    all_entry_paths = [p for _, entry_paths in entries for p in entry_paths]
    path_lanes = _classify_paths_with_ci_changes(
        root=root,
        base_source=base_source,
        head_source=head_source,
        paths=all_entry_paths,
    )
    if path_lanes is None:
        browser_entries = entries
        fresh_entries = entries
        ignored_non_browser: list[str] = []
    else:
        def _is_recipe_file(p: str) -> bool:
            m = _RECIPE_NON_MANIFEST_CODE_RE.match(p) or _RECIPE_README_RE.match(p)
            return m is not None and m.group(1) in known_recipes

        browser_entries = [
            (status, entry_paths)
            for status, entry_paths in entries
            if any(path_lanes[p]["test-host"] for p in entry_paths)
        ]
        fresh_entries = [
            (status, entry_paths)
            for status, entry_paths in entries
            if any(
                path_lanes[p]["fresh-install"]
                or _is_recipe_file(p)
                or p == "manifest.json"
                or p.endswith("/manifest.json")
                for p in entry_paths
            )
        ]
        ignored_non_browser = sorted({p for p in all_entry_paths if not path_lanes[p]["test-host"]})

    skip_fresh, fresh_reason = _evaluate_fresh_install_skip(
        entries=fresh_entries,
        full_suite=full_suite,
        recipes_changed_structure=recipes_changed_structure,
        common_recipes=common_recipes,
        fresh_closure=fresh_closure,
        fresh_closure_error=fresh_closure_error,
    )

    if recipes_changed_structure:
        return _full_scope(
            default_shards=default_shards,
            reason="recipe directory added or deleted",
            skip_fresh_install=skip_fresh,
            fresh_install_reason=fresh_reason,
        )

    changed_recipes: set[str] = set()
    readme_recipes: set[str] = set()
    screenshot_recipes: set[str] = set()
    direct_specs: set[str] = set()
    include_baselines = False

    def _fallback(reason: str) -> dict[str, Any]:
        return _full_scope(
            default_shards=default_shards,
            reason=reason,
            skip_fresh_install=skip_fresh,
            fresh_install_reason=fresh_reason,
        )

    if not browser_entries:
        return _fallback("no browser-affecting paths changed")

    try:
        scope_rules = _resolve_scope_rules(root, base_source)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        return _fallback(f"browser-scope config invalid ({error})")

    for status, paths in browser_entries:
        for path in paths:
            if path in scope_rules["global_exact"] or _BROWSER_HELPER_RE.match(path):
                return _fallback(f"shared/global path changed: {path}")

            if any(path.startswith(prefix) for prefix in scope_rules["global_prefixes"]):
                return _fallback(f"shared/global prefix changed: {path}")

            if path.startswith(("tools/", "config/", ".github/")):
                if _is_non_browser_infra_path(path, scope_rules):
                    ignored_non_browser.append(path)
                    continue
                return _fallback(f"unclassified tools/config/.github path changed: {path}")

            if status in ("A", "D", "R", "C", "T", "U") and _is_structural_path(path, known_recipes):
                return _fallback(f"structural {status} change to {path}")

            if _RECIPE_GLOBAL_STYLE_RE.match(path):
                return _fallback(f"global recipe stylesheet changed: {path}")

            # Release-only specs never run in smoke/examples projects.
            if path.startswith("tests/e2e/release.") and path.endswith(".spec.ts"):
                return _fallback(f"release spec changed: {path}")

            # 1. Recipe README.md
            m_readme = _RECIPE_README_RE.match(path)
            if m_readme and m_readme.group(1) in known_recipes:
                readme_recipes.add(m_readme.group(1))
                include_baselines = True
                continue

            # 2. Recipe spec (<recipe>/tests/<name>.spec.ts)
            m_rspec = _RECIPE_SPEC_RE.match(path)
            if m_rspec and m_rspec.group(1) in known_recipes:
                recipe, spec_name = m_rspec.group(1), m_rspec.group(2)
                direct_specs.add(f"tests/e2e/examples/recipes/{recipe}.{spec_name}")
                include_baselines = True
                continue

            # 3. Recipe screenshot baseline PNG
            m_shot = _RECIPE_SCREENSHOT_RE.match(path)
            if m_shot and m_shot.group(1) in known_recipes:
                recipe = m_shot.group(1)
                screenshot_recipes.add(recipe)
                include_baselines = True
                direct_specs.update(_recipe_generated_specs(root, recipe))
                continue

            # 4. Recipe code / manifest (<recipe>/templates|assets|src|config/** or <recipe>/manifest.json)
            m_code = _RECIPE_CODE_RE.match(path)
            if m_code and m_code.group(1) in known_recipes:
                recipe = m_code.group(1)
                if recipe in scope_rules["foundational"]:
                    return _fallback(f"foundational recipe code changed: {recipe} ({path})")
                changed_recipes.add(recipe)
                continue

            # 5. Layout screenshot baseline PNG
            if _LAYOUT_SCREENSHOT_RE.match(path):
                direct_specs.add("tests/e2e/examples/pages.spec.ts")
                include_baselines = True
                continue

            # 6. Top-level tests/e2e/<spec>.spec.ts or tests/e2e/examples/<spec>.spec.ts
            if _TOP_E2E_SPEC_RE.match(path) or _EXAMPLE_E2E_SPEC_RE.match(path):
                direct_specs.add(path)
                continue

            # 7. E2E snapshot PNG beside a top-level spec
            m_e2e_snap = _E2E_SNAPSHOT_RE.match(path)
            if m_e2e_snap:
                direct_specs.add(f"tests/e2e/{m_e2e_snap.group(1)}.spec.ts")
                continue

            # Anything outside known localized patterns fails closed to full suite.
            return _fallback(f"unclassified path outside localized patterns: {path}")

    code_closure, preview_recipes = compute_impact(graph, changed_recipes)
    changed_recipe_closures = {
        recipe: compute_impact(graph, [recipe])[0]
        for recipe in sorted(changed_recipes)
    }
    readme_only_recipes = sorted(readme_recipes - set(code_closure))
    all_preview_recipes = sorted(set(preview_recipes) | screenshot_recipes)
    relevant_example_recipes = sorted(
        (set(all_preview_recipes) | set(readme_only_recipes)) & head_example_recipes
    )

    # If a README-only edit touches a recipe with no preview examples and no dedicated spec,
    # include smoke.spec.ts + baselines.spec.ts so the targeted run executes non-zero checks.
    include_smoke = bool(changed_recipes) or any(r not in head_example_recipes for r in readme_only_recipes)

    candidate_scope: dict[str, Any] = {
        "mode": "targeted",
        "shards": 1,
        "estimated_seconds": 0.0,
        "estimated_tests": 0,
        "reason": "",
        "changed_recipes": sorted(changed_recipes),
        "changed_recipe_closures": changed_recipe_closures,
        "code_closure": code_closure,
        "preview_recipes": all_preview_recipes,
        "readme_only_recipes": readme_only_recipes,
        "readme_example_recipes": relevant_example_recipes,
        "screenshot_recipes": sorted(screenshot_recipes),
        "direct_specs": sorted(direct_specs),
        "include_baselines": include_baselines,
        "include_smoke": include_smoke,
        "skip_fresh_install": skip_fresh,
        "fresh_install_reason": fresh_reason,
    }

    # Read recorded timings (prefer trusted base_ref timings when available so PR cannot spoof shard count).
    timings_data: Any = None
    try:
        if base_source is not None:
            raw_timings = base_source.read_text("config/ci/shard-timings.json")
            if raw_timings is None:
                raw_timings = base_source.read_text("tests/shard-timings.json")
            if raw_timings is not None:
                timings_data = loads_strict_json(raw_timings)
        if timings_data is None:
            resolved_timings = Path(timings_path) if timings_path else (root / "config" / "ci" / "shard-timings.json")
            if not resolved_timings.is_file() and timings_path is None:
                resolved_timings = root / "tests" / "shard-timings.json"
            if resolved_timings.is_file() and not resolved_timings.is_symlink():
                timings_data = loads_strict_json(resolved_timings.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        return _fallback(f"timings unreadable ({error})")

    if not isinstance(timings_data, Mapping) or timings_data.get("schema") != SCHEMA or not isinstance(
        timings_data.get("tests"), Mapping
    ):
        return _fallback("timings missing or invalid schema")

    try:
        dynamic_spec_map = _build_dynamic_spec_map(root, known_recipes, graph["ctrl_owner"])
    except ValueError as error:
        return _fallback(f"spec scan failed closed ({error})")
    est_seconds, est_tests = _estimate_targeted_runtime(
        scope=candidate_scope,
        timings_data=timings_data,
        dynamic_spec_map=dynamic_spec_map,
        repo_root=root,
    )

    if est_tests == 0:
        return _fallback("targeted selection matched 0 timed tests")

    target_shards = _shards_for_seconds(est_seconds)
    if target_shards is None or target_shards > min(MAX_TARGETED_SHARDS, default_shards):
        return _fallback(
            f"estimated targeted runtime {est_seconds:.1f}s exceeds {SHARD_THRESHOLDS_S[-1][0]:.0f}s threshold"
        )

    parts: list[str] = []
    if changed_recipes:
        parts.append(f"recipes={','.join(sorted(changed_recipes))}")
        parts.append(f"closure={len(code_closure)}")
        parts.append(f"preview={len(all_preview_recipes)}")
    if readme_only_recipes:
        parts.append(f"readme_only={','.join(readme_only_recipes)}")
    if screenshot_recipes:
        parts.append(f"screenshots={','.join(sorted(screenshot_recipes))}")
    if direct_specs:
        parts.append(f"specs={len(direct_specs)}")
    if ignored_non_browser:
        parts.append(f"ignored_non_browser={len(set(ignored_non_browser))}")
    shard_word = "shard" if target_shards == 1 else "shards"
    candidate_scope["shards"] = target_shards
    candidate_scope["estimated_seconds"] = est_seconds
    candidate_scope["estimated_tests"] = est_tests
    candidate_scope["reason"] = f"targeted ({'; '.join(parts)}; ~{est_seconds:.1f}s serial -> {target_shards} {shard_word})"
    return candidate_scope


def _load_ctrl_owner(repo_root: Path) -> tuple[set[str], dict[str, str]]:
    fs = _FsSource(repo_root)
    recipes = set(fs.list_recipes())
    ctrl_owner: dict[str, str] = {}
    for recipe in recipes:
        for rel in fs.list_files(f"{recipe}/assets/controllers", suffix="_controller.js"):
            base = rel.rsplit("/", 1)[-1]
            ctrl_owner[base[: -len("_controller.js")].replace("_", "-")] = recipe
    return recipes, ctrl_owner


def filter_playwright_list(
    *,
    report: Mapping[str, Any],
    scope: Mapping[str, Any],
    repo_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Filter a Playwright `--list --reporter=json` report down to targeted tests.

    Raises `ValueError` (fail-closed) when:
    - `report` has errors or invalid structure
    - `scope["mode"] != "targeted"`
    - zero tests match overall
    - any changed recipe, readme-only recipe with preview examples, screenshot recipe,
      or direct spec matched zero tests.
    """
    if not isinstance(report, Mapping) or not isinstance(report.get("suites"), list):
        raise ValueError("not a Playwright JSON report (no suites)")
    errors = report.get("errors") or []
    if errors:
        first = errors[0]
        msg = first.get("message") if isinstance(first, Mapping) and first.get("message") is not None else first
        raise ValueError(f"Playwright reported {len(errors)} error(s) while listing: {str(msg).splitlines()[0]}")
    if scope.get("mode") != "targeted":
        raise ValueError(f"filter expects scope mode 'targeted', got {scope.get('mode')!r}")

    root = Path(repo_root)
    recipes, ctrl_owner = _load_ctrl_owner(root)
    dynamic_spec_map = _build_dynamic_spec_map(root, recipes, ctrl_owner)

    total_listed = 0
    total_selected = 0
    matched_recipes: set[str] = set()
    matched_direct_specs: set[str] = set()

    def _filter_suite(suite: Mapping[str, Any], titles: list[str], loads: str) -> dict[str, Any] | None:
        nonlocal total_listed, total_selected
        kept_specs: list[dict[str, Any]] = []
        for spec in suite.get("specs") or []:
            spec_file = str(spec.get("file") or loads)
            spec_title = str(spec.get("title") or "")
            title_path = [*titles, spec_title]
            kept_tests: list[Any] = []
            for test_entry in spec.get("tests") or []:
                total_listed += 1
                ok, hit_recipes, hit_specs = _match_test(
                    loads=loads,
                    spec_file=spec_file,
                    title_path=title_path,
                    scope=scope,
                    dynamic_spec_map=dynamic_spec_map,
                )
                if ok:
                    total_selected += 1
                    matched_recipes.update(hit_recipes)
                    matched_direct_specs.update(hit_specs)
                    kept_tests.append(test_entry)
            if kept_tests:
                kept_specs.append({**spec, "tests": kept_tests})

        kept_children: list[dict[str, Any]] = []
        for child in suite.get("suites") or []:
            child_title = child.get("title")
            next_titles = [*titles, child_title] if child_title else titles
            filtered_child = _filter_suite(child, next_titles, loads)
            if filtered_child is not None:
                kept_children.append(filtered_child)

        if not kept_specs and not kept_children:
            return None
        return {**suite, "specs": kept_specs, "suites": kept_children}

    kept_file_suites: list[dict[str, Any]] = []
    for file_suite in report["suites"]:
        loads = str(file_suite.get("file") if file_suite.get("file") is not None else file_suite.get("title") or "")
        filtered = _filter_suite(file_suite, [], loads)
        if filtered is not None:
            kept_file_suites.append(filtered)

    missing_items: list[str] = []
    closures_map = scope.get("changed_recipe_closures")
    for recipe in scope.get("changed_recipes") or ():
        candidates = (
            closures_map.get(recipe)
            if isinstance(closures_map, Mapping) and isinstance(closures_map.get(recipe), list)
            else [recipe]
        )
        if not any(candidate in matched_recipes for candidate in candidates):
            missing_items.append(f"changed recipe '{recipe}'")

    example_recipes = set(scope.get("readme_example_recipes") or ())
    for recipe in scope.get("readme_only_recipes") or ():
        if recipe in example_recipes and recipe not in matched_recipes:
            missing_items.append(f"README-only recipe '{recipe}'")

    for recipe in scope.get("screenshot_recipes") or ():
        if recipe not in matched_recipes:
            missing_items.append(f"screenshot recipe '{recipe}'")

    for spec in scope.get("direct_specs") or ():
        if spec not in matched_direct_specs and _committed_path(spec) not in matched_direct_specs:
            missing_items.append(f"direct spec '{spec}'")

    if missing_items:
        raise ValueError(
            "targeted browser selection matched zero tests for: " + ", ".join(missing_items) + " (fail-closed)"
        )

    if total_selected == 0:
        raise ValueError("zero tests matched the targeted browser scope (fail-closed)")

    filtered_report = {**report, "suites": kept_file_suites}
    return {
        "report": filtered_report,
        "total_listed": total_listed,
        "total_selected": total_selected,
        "matched_recipes": sorted(matched_recipes),
        "matched_direct_specs": sorted(matched_direct_specs),
    }


def _recipe_generated_specs(root: Path, recipe: str) -> list[str]:
    tdir = root / recipe / "tests"
    if not tdir.is_dir() or tdir.is_symlink():
        return []
    found: list[str] = []
    with os.scandir(tdir) as entries:
        for entry in sorted(entries, key=lambda e: e.name):
            if not entry.is_symlink() and entry.is_file(follow_symlinks=False) and entry.name.endswith(".spec.ts"):
                found.append(f"tests/e2e/examples/recipes/{recipe}.{entry.name}")
    return found


def _runnable_spec_paths(root: Path, file_path: str, title_path: list[str]) -> list[str]:
    m = _RECIPE_SPEC_RE.match(file_path)
    if m:
        return [f"tests/e2e/examples/recipes/{m.group(1)}.{m.group(2)}"]
    if file_path == "tests/e2e/examples/fixtures.ts" and title_path:
        fm = _FIXTURE_RECIPE_RE.match(title_path[0])
        if fm:
            return _recipe_generated_specs(root, fm.group(1))
    return [file_path]


def _select_local_specs(
    scope: Mapping[str, Any],
    *,
    repo_root: Path,
    timings_path: str | os.PathLike[str] | None = None,
) -> tuple[list[str], str, list[str]]:
    """Derive local Playwright spec commands using the exact same matching logic as `_match_test()`.

    Returns `(grepped_preview_specs, grep_expr, full_specs)`. Every test selected by `_match_test()`
    is guaranteed to run either inside `full_specs` or inside `grepped_preview_specs` matching `grep_expr`.
    """
    recipes, ctrl_owner = _load_ctrl_owner(repo_root)
    dynamic_spec_map = _build_dynamic_spec_map(repo_root, recipes, ctrl_owner)

    changed_recipes = set(scope.get("changed_recipes") or ())
    code_closure = set(scope.get("code_closure") or ())
    preview_recipes = set(scope.get("preview_recipes") or ())
    readme_only = set(scope.get("readme_only_recipes") or ())
    screenshot_recipes = set(scope.get("screenshot_recipes") or ())
    target_preview = sorted(preview_recipes | readme_only | screenshot_recipes)
    target_preview_set = set(target_preview)
    target_recipe_specs = code_closure | readme_only | screenshot_recipes
    non_example_readme = readme_only - set(scope.get("readme_example_recipes") or ())
    has_code_changes = bool(changed_recipes)

    grep_expr = "|".join(f"{re.escape(r)}/" for r in target_preview) if target_preview else ""
    grep_re = re.compile(grep_expr) if grep_expr else None

    grepped_preview_specs: set[str] = (
        {"tests/e2e/examples/examples.spec.ts", "tests/e2e/examples/fit.spec.ts", "tests/e2e/a11y.spec.ts"}
        if target_preview
        else set()
    )
    full_specs: set[str] = set(scope.get("direct_specs") or ())

    if scope.get("include_baselines"):
        full_specs.add("tests/e2e/examples/baselines.spec.ts")
    if has_code_changes or scope.get("include_smoke"):
        full_specs.add("tests/e2e/smoke.spec.ts")
    if has_code_changes:
        full_specs.add("tests/e2e/hostile-props.spec.ts")
        if any(mapped & code_closure for mapped in _LAYOUT_PAGE_RECIPES.values()):
            full_specs.add("tests/e2e/examples/pages.spec.ts")
        if _VALUE_MATRIX_ALL_RECIPES & code_closure:
            full_specs.add("tests/e2e/lab.value-matrix.spec.ts")
        if _OVERLAY_RECIPES & code_closure:
            full_specs.add("tests/e2e/lab.overlays.spec.ts")
        for spec_path, (_, rules, _) in _TITLE_RULE_SPECS.items():
            if any(mapped & code_closure for _, mapped in rules):
                full_specs.add(spec_path)
        if any(mapped & code_closure for _, mapped in _A11Y_URL_RULES):
            full_specs.add("tests/e2e/a11y.spec.ts")
        if _FIT_SPECIAL_RECIPES & target_preview_set:
            full_specs.add("tests/e2e/examples/fit.spec.ts")
    if target_preview_set & {"alert", "data-table", "pagination"}:
        full_specs.add("tests/e2e/contrast.spec.ts")

    for recipe in sorted(target_recipe_specs):
        full_specs.update(_recipe_generated_specs(repo_root, recipe))
    for spec_path, mapped in sorted(SPEC_RECIPES.items()):
        if (set(mapped) | set(dynamic_spec_map.get(spec_path, ()))) & (code_closure | non_example_readme):
            full_specs.add(spec_path)
    for spec_path, mapped in sorted(dynamic_spec_map.items()):
        if _RECIPE_SPEC_RE.match(spec_path) or spec_path in SPEC_RECIPES or spec_path in _SPECIAL_GRANULAR_SPECS:
            continue
        gen_m = _GENERATED_SPEC_RE.match(spec_path)
        if gen_m:
            if (set(mapped) | {gen_m.group(1)}) & target_recipe_specs:
                full_specs.add(spec_path)
        elif (not mapped and has_code_changes) or (mapped & (code_closure | non_example_readme)):
            full_specs.add(spec_path)

    # Direct `_match_test()` pass over recorded Chromium timings guarantees 100% parity with CI filtering,
    # including fail-closed rules for unrecognized routes/titles.
    resolved_timings = Path(timings_path) if timings_path else (repo_root / "config" / "ci" / "shard-timings.json")
    if not resolved_timings.is_file() and timings_path is None:
        resolved_timings = repo_root / "tests" / "shard-timings.json"
    if resolved_timings.is_file() and not resolved_timings.is_symlink():
        try:
            timings_data = loads_strict_json(resolved_timings.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            timings_data = None
        if isinstance(timings_data, Mapping) and isinstance(timings_data.get("tests"), Mapping):
            for key in timings_data["tests"]:
                parsed = _parse_timing_key(key)
                if parsed is None:
                    continue
                project, file_path, title_path = parsed
                if project not in ("smoke", "examples"):
                    continue
                matched, _, _ = _match_test(
                    loads=file_path,
                    spec_file=file_path,
                    title_path=title_path,
                    scope=scope,
                    dynamic_spec_map=dynamic_spec_map,
                )
                if not matched:
                    continue
                joined_title = " › ".join(title_path)
                for runnable in _runnable_spec_paths(repo_root, file_path, title_path):
                    if runnable in grepped_preview_specs and grep_re is not None and grep_re.search(joined_title):
                        continue
                    full_specs.add(runnable)

    grepped_preview_specs -= full_specs
    return sorted(grepped_preview_specs), grep_expr, sorted(full_specs)


def format_local_hint(
    scope: Mapping[str, Any],
    *,
    repo_root: str | os.PathLike[str],
    timings_path: str | os.PathLike[str] | None = None,
) -> str:
    """Format human-readable local browser guidance for `tools/check --changed`."""
    mode = scope.get("mode", "full")
    shards = scope.get("shards", DEFAULT_SHARDS)
    reason = scope.get("reason", "")
    lines: list[str] = []

    if mode != "targeted":
        lines.append(f"[test-host] Toolkit browser verification (Playwright Chromium — full: {shards} shards; {reason})")
        lines.append("  node --test 'tests/e2e/*.test.mjs'")
        lines.append("  npx playwright test --project=smoke --project=examples --workers=2")
        lines.append("  # Against Docker test host, prefix with TEST_HOST_URL=https://localhost (with XDEBUG_MODE=off).")
        return "\n".join(lines)

    est_s = scope.get("estimated_seconds")
    est_note = f", ~{est_s:.1f}s serial" if _is_valid_number(est_s) else ""
    shard_word = "shard" if shards == 1 else "shards"
    lines.append(
        f"[test-host] Toolkit browser verification (Playwright Chromium — targeted: {shards} {shard_word}{est_note})"
    )

    detail_parts: list[str] = []
    if scope.get("changed_recipes"):
        detail_parts.append(f"recipes={', '.join(scope['changed_recipes'])}")
    if scope.get("code_closure"):
        detail_parts.append(f"closure={', '.join(scope['code_closure'])}")
    if scope.get("preview_recipes"):
        detail_parts.append(f"preview={', '.join(scope['preview_recipes'])}")
    if scope.get("readme_only_recipes"):
        detail_parts.append(f"readme-only={', '.join(scope['readme_only_recipes'])}")
    if scope.get("direct_specs"):
        detail_parts.append(f"specs={', '.join(scope['direct_specs'])}")
    if detail_parts:
        lines.append(f"  Scope: {'; '.join(detail_parts)}")

    lines.append("  node --test 'tests/e2e/*.test.mjs'")

    grepped_specs, grep_expr, full_specs = _select_local_specs(
        scope,
        repo_root=Path(repo_root),
        timings_path=timings_path,
    )
    if grepped_specs and grep_expr:
        quoted_specs = " ".join(shlex.quote(s) for s in grepped_specs)
        lines.append(
            f"  npx playwright test --project=smoke --project=examples --workers=2 {quoted_specs} --grep {shlex.quote(grep_expr)}"
        )
    if full_specs:
        quoted_full = " ".join(shlex.quote(s) for s in full_specs)
        lines.append(f"  npx playwright test --project=smoke --project=examples --workers=2 {quoted_full}")

    lines.append("  # Full suite: npx playwright test --project=smoke --project=examples --workers=2")
    lines.append("  # Against Docker test host, prefix with TEST_HOST_URL=https://localhost (with XDEBUG_MODE=off).")
    return "\n".join(lines)


def _cmd_scope(args: argparse.Namespace) -> int:
    entries: list[tuple[str, list[str]]] | None = []
    if args.name_status is not None:
        try:
            raw = sys.stdin.read() if args.name_status == "-" else Path(args.name_status).read_text(encoding="utf-8")
            entries = parse_name_status(raw)
        except (OSError, UnicodeDecodeError) as error:
            print(f"select-browser-tests: cannot read {args.name_status}: {error}", file=sys.stderr)
            entries = None
    elif args.files:
        entries = [("M", [f]) for f in args.files if f]

    scope = compute_scope(
        repo_root=args.repo_root,
        entries=entries,
        base_ref=args.base,
        timings_path=args.timings,
        default_shards=args.default_shards,
        full_suite=args.full_suite,
        full_reason=args.full_reason,
    )
    return _emit_scope(scope, args)


def _emit_scope(scope: Mapping[str, Any], args: argparse.Namespace) -> int:
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(dumps_strict_json(scope, compact=True) + "\n", encoding="utf-8")

    if args.format == "local":
        print(format_local_hint(scope, repo_root=args.repo_root, timings_path=args.timings))
    else:
        print(dumps_strict_json(scope, compact=False))
    return 0


def _cmd_filter(args: argparse.Namespace) -> int:
    try:
        report = loads_strict_json(Path(args.list).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(f"::error title=Targeted browser selection::cannot read test list {args.list}: {error}", file=sys.stderr)
        return 1

    try:
        scope = loads_strict_json(Path(args.scope).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(f"::error title=Targeted browser selection::cannot read scope {args.scope}: {error}", file=sys.stderr)
        return 1

    try:
        result = filter_playwright_list(report=report, scope=scope, repo_root=args.repo_root)
    except ValueError as error:
        print(f"::error title=Targeted browser selection::{error}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dumps_strict_json(result["report"], compact=True) + "\n", encoding="utf-8")

    shards = scope.get("shards", 1)
    shard_word = "shard" if shards == 1 else "shards"
    reason = scope.get("reason") or "targeted"
    print(
        f"Targeted browser selection: {result['total_selected']} of {result['total_listed']} tests selected "
        f"across {shards} {shard_word} ({reason})"
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="select_browser_tests.py",
        description="Targeted browser test selection and fresh-install closure scoping.",
    )
    subparsers = parser.add_subparsers(dest="command")

    scope_p = subparsers.add_parser("scope", help="Compute browser test scope and fresh-install skip decision.")
    scope_p.add_argument("--repo-root", default=".", help="Repository root directory (default: .)")
    scope_p.add_argument("--base", default=None, help="Trusted comparison base git ref for union graph/timings")
    scope_p.add_argument("--name-status", default=None, help="Path to `git diff --name-status` output (or '-' for stdin)")
    scope_p.add_argument("--files", nargs="+", default=None, help="Changed file paths (assumed status M)")
    scope_p.add_argument("--timings", default=None, help="Path to shard-timings.json")
    scope_p.add_argument("--default-shards", type=int, default=DEFAULT_SHARDS, help="Full-run Chromium shard count")
    scope_p.add_argument("--full-suite", action="store_true", help="Force full browser suite and unconditional fresh-install")
    scope_p.add_argument("--full-reason", default="", help="Human-readable reason when --full-suite is set")
    scope_p.add_argument("--out", default=None, help="Write compact scope JSON to this file")
    scope_p.add_argument("--format", choices=("json", "local"), default="json", help="Stdout format")

    filter_p = subparsers.add_parser("filter", help="Filter Playwright JSON --list output to targeted tests.")
    filter_p.add_argument("--list", required=True, help="Input Playwright JSON --list file")
    filter_p.add_argument("--scope", required=True, help="Input scope JSON file")
    filter_p.add_argument("--out", required=True, help="Output filtered Playwright JSON file")
    filter_p.add_argument("--repo-root", default=".", help="Repository root directory (default: .)")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return 64 if code != 0 else 0

    if args.command == "scope":
        return _cmd_scope(args)
    if args.command == "filter":
        return _cmd_filter(args)
    parser.print_usage(sys.stderr)
    return 64


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
