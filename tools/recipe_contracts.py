#!/usr/bin/env python3
"""Static contract checker for UXor recipes (templates, manifests, and README Twig examples).

Catches cross-recipe defects that the test host (which installs every recipe and package globally)
and Twig syntax linting cannot detect on their own:

- Direct manifest.json dependencies.recipe & dependencies.composer completeness (including twig/extra-bundle
  for html_cva() and constraint compatibility with test-host/composer.lock);
- Valid <twig:Component prop="value"> enum / CVA variant literals, boolean `:prop="true"` bindings,
  and `in [...]` allowlists feeding child component variants;
- POST <form> actions sanitized with uxor_safe_url('same_origin', null) AND enclosed in an action guard;
- No duplicate `form_errors(form)` alongside `form_widget(form)` on the same rendering path;
- No `app.flashes` inside templates or README examples extending `layouts/*` (base.html.twig drains flashes into toasts);
- No `data-turbo-temporary` in recipe templates (use `uxor-ephemeral`; see docs/NOTES.md);
- No `logout_path(` in recipe templates or README examples (leaks CSRF token in query string);
- No `uxor-ephemeral` or secret-like expressions inside ARIA live regions (`role="status"`, `role="alert"`, `aria-live`);
- No secret-like expressions or capability URLs in `<twig:CopyButton value="...">` (templates and READMEs);
- No dynamic `querySelector(this.*Value)` in recipe Stimulus controllers (require exact-single-match `querySelectorAll`);
- No shadowed outer component props referenced inside nested `<twig:Child>` blocks without passing them through.

Usage:
  python3 -I -B tools/recipe_contracts.py
"""

from collections.abc import Mapping, Sequence
import os
from pathlib import Path
import posixpath
import re
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, dumps_strict_json, list_recipes, load_strict_json, read_utf8, walk_files  # noqa: E402

LIVE_REGION_COMPONENTS: frozenset[str] = frozenset({"Alert", "Toast", "Toast:Stream"})

_TWIG_COMMENT_RE = re.compile(r"\{#[\s\S]*?#\}")
_PROPS_TAG_RE = re.compile(r"\{%-?\s*props\b([\s\S]*?)-?%\}")
_DOC_TYPE_RE = re.compile(r"^##\s+(\S+)")
_PROP_NAME_RE = re.compile(r"^([A-Za-z_]\w*)(?:\s*=|,|\Z)", re.ASCII)
_SINGLE_QUOTED_RE = re.compile(r"^'[^']+'\Z")
_CVA_START_RE = re.compile(r"\b(?:html_)?cva\s*\(", re.ASCII)
_CVA_PROP_KEY_RE = re.compile(r"""(?:'([^']+)'|"([^"]+)"|([A-Za-z_][\w-]*))\s*:\s*\{""", re.ASCII)
_CVA_VARIANT_KEY_RE = re.compile(r"""(?:'([^']+)'|"([^"]+)"|([A-Za-z_][\w-]*))\s*:""", re.ASCII)
_TWIG_OPEN_TAG_RE = re.compile(r"<twig:([A-Z][A-Za-z0-9:_-]*)\b", re.ASCII)
_TWIG_CLOSE_TAG_RE = re.compile(r"</twig:([A-Z][A-Za-z0-9:_-]*)\s*>", re.ASCII)
_TRAILING_SLASH_RE = re.compile(r"/\s*\Z")
_ATTR_NAME_RE = re.compile(r"(:?[A-Za-z_][\w:-]*)(?:\s*=\s*)?", re.ASCII)
_ALLOWLIST_RE = re.compile(r"\{%-?\s*set\s+([A-Za-z_]\w*)\s*=\s*[^%]*?\bin\s*\[([^\]]+)\]", re.ASCII)
_QUOTED_LITERAL_RE = re.compile(r"""'([^']+)'|"([^"]+)\"""")
_FENCE_RE = re.compile(r"^```([a-z0-9_-]*)(?:[^\n]*)\n([\s\S]*?)^```", re.MULTILINE)

_AS_LIVE_COMPONENT_RE = re.compile(r"#\[AsLiveComponent\b", re.ASCII)
_PHP_NS_DECL_RE = re.compile(r"\bnamespace\s+([A-Za-z_][A-Za-z0-9_\\]*)\s*;", re.ASCII)
_PHP_NS_REF_RE = re.compile(r"(?<![A-Za-z0-9_\\])\\?(App\\UXor\\[A-Za-z0-9_]+)\b", re.ASCII)
_TWIG_TEMPLATE_REF_RE = re.compile(
    r"""(?:\{%-?\s*(?:extends|include|use|embed|form_theme)\b[^%]*?|\binclude\s*\(\s*)['"]([^'"]+\.html\.twig)['"]""",
    re.ASCII,
)
_UXOR_CTRL_IDENT_RE = re.compile(r"\b(uxor-[a-z0-9-]+)\b", re.ASCII)
# Intentional optional/soft integration hooks in form-theme/templates/form/uxor_layout.html.twig:
# those widget recipes depend on form-theme in their own manifest.json so form-theme stays standalone.
_OPTIONAL_SOFT_RECIPE_REFS: frozenset[tuple[str, str]] = frozenset(
    {
        ("form-theme", "autocomplete"),
        ("form-theme", "date-picker"),
        ("form-theme", "dropzone"),
        ("form-theme", "editor"),
        ("form-theme", "markdown-editor"),
    }
)
_DYNAMIC_QUERY_SELECTOR_RE = re.compile(r"\bquerySelector\s*\(\s*(this\.[A-Za-z_]\w*Value)\b", re.ASCII)
_SAFE_ATTR_OR_URL_RE = re.compile(r"\|uxor_safe_(?:attributes|url)\b", re.ASCII)
_FORM_LAYOUT_RE = re.compile(r"form/uxor_layout\.html\.twig")
_UX_ICON_RE = re.compile(r"<twig:ux:icon\b|\bux_icon\s*\(", re.ASCII)
_TAILWIND_FILTER_RE = re.compile(r"\|tailwind_(?:classes|merge)\b", re.ASCII)
_PROPS_OPEN_RE = re.compile(r"\{%-?\s*props\b", re.ASCII)
_TURBO_TEMPORARY_RE = re.compile(r"\bdata-turbo-temporary\b", re.ASCII)
_LOGOUT_FN_RE = re.compile(r"\blogout_(?:path|url)\s*\(", re.ASCII)
_SAME_ORIGIN_RE = re.compile(r"""\|\s*uxor_safe_url\s*\(\s*['"]same_origin['"]\s*,\s*null\s*\)""", re.ASCII)
_POST_METHOD_RE = re.compile(r"""\bmethod\s*=\s*["']post["']""", re.IGNORECASE | re.ASCII)
_ACTION_ATTR_RE = re.compile(r"""\baction\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE | re.ASCII)
_TWIG_PRINT_ONLY_RE = re.compile(r"^\{\{-?\s*([\s\S]*?)\s*-?\}\}\Z")
_IDENT_ONLY_RE = re.compile(r"^[A-Za-z_]\w*\Z", re.ASCII)
_DATA_CONTROLLER_RE = re.compile(r"""\bdata-controller\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE | re.ASCII)
_UXOR_EPHEMERAL_RE = re.compile(r"\buxor-ephemeral\b", re.IGNORECASE | re.ASCII)
_TWIG_EXPR_CHUNK_RE = re.compile(r"\{\{([\s\S]*?)\}\}|\{%([\s\S]*?)%\}")
_FORM_ERRORS_RE = re.compile(r"\{\{\s*form_errors\(\s*form\s*\)\s*\}\}")
_FORM_WIDGET_RE = re.compile(r"\{\{\s*form_widget\(\s*form\s*\)\s*\}\}")
_FORM_ERRORS_TO_WIDGET_RE = re.compile(
    r"\{\{\s*form_errors\(\s*form\s*\)\s*\}\}([\s\S]*?)\{\{\s*form_widget\(\s*form\s*\)\s*\}\}"
)
_ELSE_OR_ELSEIF_RE = re.compile(r"\{%-?\s*else(?:if)?\b", re.ASCII)
_EXTENDS_LAYOUTS_RE = re.compile(r"""\{%-?\s*extends\s+['"]layouts/""", re.ASCII)
_APP_FLASHES_RE = re.compile(r"\bapp\.flashes\b", re.ASCII)

_SECRET_ID_RE = re.compile(r"(?:token|secret|password|api_?key)", re.IGNORECASE | re.ASCII)
_NON_SECRET_SUFFIX_RE = re.compile(
    r"(?:Title|Description|Label|Placeholder|Hint|Help|Count|Length|Name|Strength|Status|"
    r"Message|Error|Errors|Heading|Text|Prompt|Action|Href|Url|Path|Prefix|Id|Ids)\Z",
    re.IGNORECASE | re.ASCII,
)
_CAPABILITY_LITERAL_RE = re.compile(
    r"/(?:invite|invitations?|reset(?:-?password)?|verify(?:-?email)?|magic-?link|confirm-?email|oauth|callback|one-?time)(?:/|\?|#|\Z)"
    r"|[?&](?:token|sig|signature|secret|key|api_?key|auth|code|password|access_token)="
    r"|\b(?:ux_live_|sk_live_|sk_test_|ghp_|gho_)",
    re.IGNORECASE | re.ASCII,
)
_WORD_IDENT_RE = re.compile(r"\b[A-Za-z_]\w*\b", re.ASCII)
_LIVE_REGION_ATTR_RE = re.compile(
    r"""\b(?:role\s*=\s*(?:"(?:status|alert)"|'(?:status|alert)')|aria-live\s*=\s*(?:"(?:polite|assertive)"|'(?:polite|assertive)'))""",
    re.IGNORECASE | re.ASCII,
)
_HTML_TAG_START_RE = re.compile(r"<([a-z][a-z0-9-]*)(?=[\s/>])", re.IGNORECASE | re.ASCII)
_TRAILING_SELF_CLOSE_RE = re.compile(r"/\s*>\Z")
_SET_ASSIGN_RE = re.compile(r"\{%-?\s*set\s+([A-Za-z_]\w*)\s*=([\s\S]*?)-?%\}", re.ASCII)
_IF_CONTROL_RE = re.compile(r"\{%-?\s*(if|elseif|else|endif)\b([\s\S]*?)-?%\}", re.ASCII)
_SEMVER_RE = re.compile(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", re.ASCII)
_CONSTRAINT_BRANCH_SPLIT_RE = re.compile(r"\|\|?")
_CONSTRAINT_PART_SPLIT_RE = re.compile(r"[,\s]+")
_CONSTRAINT_OP_RE = re.compile(r"^(>=|<=|>|<|==|=)(.+)\Z")


def strip_twig_comments(source: str) -> str:
    """Strip Twig comments `{# ... #}`."""
    return _TWIG_COMMENT_RE.sub("", source)


def strip_quoted_strings(source: str) -> str:
    """Replace single- and double-quoted Twig string literals with spaces in a single O(n) pass."""
    out: list[str] = []
    quote: str | None = None
    i = 0
    length = len(source)
    while i < length:
        ch = source[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
                out.append(" ")
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_balanced_braces(source: str, open_index: int) -> str | None:
    depth = 0
    quote: str | None = None
    i = open_index
    length = len(source)
    while i < length:
        ch = source[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[open_index + 1 : i]
        i += 1
    return None


def _parse_top_level_cva_variants(block: str, out_map: dict[str, list[str]]) -> None:
    i = 0
    length = len(block)
    while i < length:
        while i < length and (block[i].isspace() or block[i] == ","):
            i += 1
        if i >= length:
            break
        key_match = _CVA_PROP_KEY_RE.match(block, i)
        if key_match is None:
            i += 1
            continue
        prop_name = key_match.group(1) or key_match.group(2) or key_match.group(3)
        assert prop_name is not None
        brace_idx = key_match.end() - 1
        inner = _extract_balanced_braces(block, brace_idx)
        if inner is None:
            break
        keys: dict[str, None] = {}
        j = 0
        inner_len = len(inner)
        while j < inner_len:
            while j < inner_len and (inner[j].isspace() or inner[j] == ","):
                j += 1
            if j >= inner_len:
                break
            k_match = _CVA_VARIANT_KEY_RE.match(inner, j)
            if k_match is None:
                j += 1
                continue
            variant_key = k_match.group(1) or k_match.group(2) or k_match.group(3)
            assert variant_key is not None
            keys[variant_key] = None
            j = k_match.end()
            # Skip value expression until top-level comma
            q: str | None = None
            paren = 0
            bracket = 0
            brace = 0
            while j < inner_len:
                c = inner[j]
                if q is not None:
                    if c == "\\":
                        j += 2
                        continue
                    if c == q:
                        q = None
                    j += 1
                    continue
                if c in ("'", '"'):
                    q = c
                elif c == "(":
                    paren += 1
                elif c == ")":
                    paren -= 1
                elif c == "[":
                    bracket += 1
                elif c == "]":
                    bracket -= 1
                elif c == "{":
                    brace += 1
                elif c == "}":
                    brace -= 1
                elif c == "," and paren == 0 and bracket == 0 and brace == 0:
                    j += 1
                    break
                j += 1
        if keys:
            out_map[prop_name] = list(keys.keys())
        i = brace_idx + len(inner) + 2


def parse_component_schema(source: str) -> dict[str, Any]:
    """Extract `{%- props ... -%}` and `html_cva(variants: { ... })` schemas from a component template."""
    props: dict[str, dict[str, Any]] = {}
    cva_variants: dict[str, list[str]] = {}

    props_match = _PROPS_TAG_RE.search(source)
    if props_match is not None:
        doc_type: str | None = None
        for raw_line in props_match.group(1).split("\n"):
            line = raw_line.strip()
            if not line:
                continue
            doc_match = _DOC_TYPE_RE.match(line)
            if doc_match is not None:
                doc_type = doc_match.group(1)
                continue
            prop_match = _PROP_NAME_RE.match(line)
            if prop_match is not None:
                name = prop_match.group(1)
                enum_values: list[str] | None = None
                is_boolean = False
                if doc_type is not None:
                    is_boolean = doc_type in ("boolean", "bool")
                    parts = [p for p in doc_type.split("|") if p != "null"]
                    if parts and all(_SINGLE_QUOTED_RE.match(p) is not None for p in parts):
                        enum_values = list(dict.fromkeys(p[1:-1] for p in parts))
                props[name] = {"enum_values": enum_values, "is_boolean": is_boolean}
                doc_type = None

    cva_match = _CVA_START_RE.search(source)
    if cva_match is not None:
        variants_idx = source.find("variants:", cva_match.start())
        if variants_idx >= 0:
            open_brace = source.find("{", variants_idx)
            if open_brace >= 0:
                variants_block = _extract_balanced_braces(source, open_brace)
                if variants_block is not None:
                    _parse_top_level_cva_variants(variants_block, cva_variants)

    return {"props": props, "cva_variants": cva_variants}


def extract_twig_component_tags(source: str) -> list[dict[str, Any]]:
    """Extract `<twig:ComponentName ...>` opening tags (name + attribute string), ignoring `<twig:block` and `<twig:ux:`."""
    clean = strip_twig_comments(source)
    tags: list[dict[str, Any]] = []
    length = len(clean)
    for match in _TWIG_OPEN_TAG_RE.finditer(clean):
        name = match.group(1)
        i = match.end()
        quote: str | None = None
        twig_depth = 0
        while i < length:
            two = clean[i : i + 2]
            if quote is None and two in ("{{", "{%"):
                twig_depth += 1
                i += 2
                continue
            if quote is None and twig_depth > 0 and two in ("}}", "%}"):
                twig_depth -= 1
                i += 2
                continue
            ch = clean[i]
            if quote is not None:
                if ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
                continue
            if ch in ('"', "'"):
                quote = ch
                i += 1
                continue
            if ch == ">" and twig_depth == 0:
                raw_between = clean[match.end() : i]
                self_closing = _TRAILING_SLASH_RE.search(raw_between) is not None
                raw_attrs = _TRAILING_SLASH_RE.sub("", raw_between)
                tags.append(
                    {
                        "name": name,
                        "raw_attrs": raw_attrs,
                        "index": match.start(),
                        "end_index": i + 1,
                        "self_closing": self_closing,
                    }
                )
                break
            i += 1
    return tags


def _extract_twig_component_elements(source: str) -> list[dict[str, str]]:
    clean = strip_twig_comments(source)
    tokens: list[dict[str, Any]] = []
    for tag in extract_twig_component_tags(clean):
        if not tag["self_closing"]:
            tokens.append(
                {
                    "type": "open",
                    "name": tag["name"],
                    "raw_attrs": tag["raw_attrs"],
                    "index": tag["index"],
                    "body_start": tag["end_index"],
                }
            )
    for m in _TWIG_CLOSE_TAG_RE.finditer(clean):
        tokens.append({"type": "close", "name": m.group(1), "index": m.start()})
    tokens.sort(key=lambda item: item["index"])

    elements: list[dict[str, str]] = []
    stack: list[dict[str, Any]] = []
    for tok in tokens:
        if tok["type"] == "open":
            stack.append(tok)
            continue
        for idx in range(len(stack) - 1, -1, -1):
            if stack[idx]["name"] == tok["name"]:
                opened = stack.pop(idx)
                elements.append(
                    {
                        "name": opened["name"],
                        "raw_attrs": opened["raw_attrs"],
                        "body": clean[opened["body_start"] : tok["index"]],
                    }
                )
                break
    return elements


def _parse_tag_attrs(raw_attrs: str) -> list[dict[str, Any]]:
    attrs: list[dict[str, Any]] = []
    i = 0
    length = len(raw_attrs)
    while i < length:
        while i < length and raw_attrs[i].isspace():
            i += 1
        if i >= length:
            break
        two = raw_attrs[i : i + 2]
        if two in ("{{", "{%"):
            close = "}}" if two == "{{" else "%}"
            end = raw_attrs.find(close, i + 2)
            i = end + 2 if end >= 0 else length
            continue
        name_match = _ATTR_NAME_RE.match(raw_attrs, i)
        if name_match is None:
            i += 1
            continue
        raw_name = name_match.group(1)
        has_eq = "=" in name_match.group(0)
        i = name_match.end()
        if not has_eq:
            continue
        if i >= length or raw_attrs[i] not in ('"', "'"):
            while i < length and not raw_attrs[i].isspace():
                i += 1
            continue
        quote = raw_attrs[i]
        i += 1
        start = i
        while i < length:
            if raw_attrs[i] == "\\":
                i += 2
                continue
            if raw_attrs[i] == quote:
                break
            i += 1
        value = raw_attrs[start:i]
        i += 1
        bound = raw_name.startswith(":")
        attrs.append({"bound": bound, "name": raw_name[1:] if bound else raw_name, "value": value})
    return attrs


def _extract_allowlists(source: str) -> dict[str, list[str]]:
    allowlists: dict[str, list[str]] = {}
    for m in _ALLOWLIST_RE.finditer(source):
        var_name = m.group(1)
        raw_items = m.group(2)
        literals = [item.group(1) or item.group(2) for item in _QUOTED_LITERAL_RE.finditer(raw_items)]
        if literals:
            allowlists[var_name] = [lit for lit in literals if lit is not None]
    return allowlists


def _extract_markdown_fences(markdown: str) -> list[dict[str, str]]:
    return [{"lang": m.group(1), "body": m.group(2)} for m in _FENCE_RE.finditer(markdown)]


def _has_composer_pkg(composer_list: Sequence[str] | None, pkg_name: str) -> bool:
    return any(entry == pkg_name or entry.startswith(f"{pkg_name}:") for entry in (composer_list or ()))


def _component_name_from_template_path(rel_path: str) -> str | None:
    prefix = "templates/components/"
    suffix = ".html.twig"
    if not rel_path.startswith(prefix) or not rel_path.endswith(suffix):
        return None
    return rel_path[len(prefix) : -len(suffix)].replace("/", ":")


def _allowed_values_for(schema: Mapping[str, Any], prop_name: str) -> list[str] | None:
    prop_def = schema["props"].get(prop_name)
    doc_enum: list[str] | None = prop_def["enum_values"] if prop_def is not None else None
    cva: list[str] | None = schema["cva_variants"].get(prop_name)
    if doc_enum is not None and cva is not None:
        return list(dict.fromkeys([*doc_enum, *cva]))
    return doc_enum if doc_enum is not None else cva


def _find_ephemeral_twig_identifier(expr: str) -> str | None:
    cleaned = strip_quoted_strings(expr)
    for match in _WORD_IDENT_RE.finditer(cleaned):
        ident = match.group(0)
        if _SECRET_ID_RE.search(ident) is not None and _NON_SECRET_SUFFIX_RE.search(ident) is None:
            return ident
    return None


def _check_copy_button_value(where: str, tag: Mapping[str, Any], problems: list[str]) -> None:
    if tag["name"] != "CopyButton":
        return
    val_attr = next((a for a in _parse_tag_attrs(tag["raw_attrs"]) if a["name"] == "value"), None)
    if val_attr is None:
        return
    raw = val_attr["value"] or ""
    if val_attr["bound"] or "{{" in raw:
        if _SECRET_ID_RE.search(raw) is not None:
            problems.append(
                f"{where}: <twig:CopyButton> passes secret-like expression {dumps_strict_json(raw)} to value "
                '(kept in DOM/Turbo snapshots); use target="#..." inside a uxor-ephemeral element instead'
            )
        return
    if _CAPABILITY_LITERAL_RE.search(raw) is not None:
        problems.append(
            f"{where}: <twig:CopyButton> passes capability-style URL or secret {dumps_strict_json(raw)} to literal value "
            '(use value for public URLs and non-secret text only; render secrets or capability URLs inside '
            'uxor-ephemeral and copy via target="#...")'
        )


def _strip_js_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    length = len(source)
    while i < length:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < length else ""
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            while i < length:
                c = source[i]
                out.append(c)
                if c == "\\":
                    i += 1
                    if i < length:
                        out.append(source[i])
                    i += 1
                    continue
                i += 1
                if c == quote:
                    break
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < length and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < length and not (source[i] == "*" and i + 1 < length and source[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_twig_output_expressions(source: str) -> list[str]:
    out: list[str] = []
    i = 0
    length = len(source)
    while i < length:
        start = source.find("{{", i)
        if start == -1:
            break
        j = start + 2
        quote: str | None = None
        while j < length:
            ch = source[j]
            if quote is not None:
                if ch == "\\":
                    j += 2
                    continue
                if ch == quote:
                    quote = None
                j += 1
                continue
            if ch in ('"', "'"):
                quote = ch
                j += 1
                continue
            if source.startswith("}}", j):
                inner = source[start + 2 : j]
                if inner.startswith("-"):
                    inner = inner[1:]
                if inner.endswith("-"):
                    inner = inner[:-1]
                out.append(inner.strip())
                i = j + 2
                break
            j += 1
        if j >= length:
            break
    return out


def _find_html_tag_end(source: str, start_index: int) -> int:
    i = start_index
    length = len(source)
    quote: str | None = None
    while i < length:
        if quote is None and source.startswith("{{", i):
            close = source.find("}}", i + 2)
            i = length if close == -1 else close + 2
            continue
        if quote is None and source.startswith("{%", i):
            close = source.find("%}", i + 2)
            i = length if close == -1 else close + 2
            continue
        ch = source[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == ">":
            return i
        i += 1
    return -1


def _find_matching_html_close(source: str, tag_name: str, from_index: int) -> int:
    token_re = re.compile(rf"<(/?){re.escape(tag_name)}(?=[\s/>])", re.IGNORECASE | re.ASCII)
    depth = 1
    pos = from_index
    while True:
        m = token_re.search(source, pos)
        if m is None:
            return -1
        end = _find_html_tag_end(source, m.end())
        if end == -1:
            return -1
        raw = source[m.start() : end + 1]
        if m.group(1) == "/":
            depth -= 1
            if depth == 0:
                return m.start()
        elif _TRAILING_SELF_CLOSE_RE.search(raw) is None:
            depth += 1
        pos = end + 1


def _extract_live_region_elements(source: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    pos = 0
    while True:
        match = _HTML_TAG_START_RE.search(source, pos)
        if match is None:
            break
        tag_name = match.group(1).lower()
        tag_end = _find_html_tag_end(source, match.end())
        if tag_end == -1:
            break
        open_tag = source[match.start() : tag_end + 1]
        live_match = _LIVE_REGION_ATTR_RE.search(open_tag)
        if live_match is None:
            pos = tag_end + 1
            continue
        if _TRAILING_SELF_CLOSE_RE.search(open_tag) is not None:
            out.append({"open_tag": open_tag, "body": "", "marker": live_match.group(0)})
            pos = tag_end + 1
            continue
        close_start = _find_matching_html_close(source, tag_name, tag_end + 1)
        body = source[tag_end + 1 :] if close_start == -1 else source[tag_end + 1 : close_start]
        out.append({"open_tag": open_tag, "body": body, "marker": live_match.group(0)})
        pos = tag_end + 1
    return out


def _extract_html_opening_tags(source: str, tag_name: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    tag_re = re.compile(rf"<{re.escape(tag_name)}(?=[\s/>])", re.IGNORECASE | re.ASCII)
    length = len(source)
    for match in tag_re.finditer(source):
        i = match.end()
        quote: str | None = None
        while i < length:
            if source.startswith("{{", i):
                close = source.find("}}", i + 2)
                i = length if close == -1 else close + 2
                continue
            if source.startswith("{%", i):
                close = source.find("%}", i + 2)
                i = length if close == -1 else close + 2
                continue
            ch = source[i]
            if quote is not None:
                if ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in ('"', "'"):
                quote = ch
            elif ch == ">":
                out.append({"tag": source[match.start() : i + 1], "start": match.start()})
                break
            i += 1
    return out


def _has_enclosing_action_guard(source: str, position: int, expr: str) -> bool:
    before = source[:position]
    id_re = re.compile(rf"(?<![.\w]){re.escape(expr)}(?!\w)", re.ASCII) if _IDENT_ONLY_RE.match(expr) else None
    derived_guards: set[str] = set()
    if id_re is not None:
        for assign in _SET_ASSIGN_RE.finditer(before):
            if id_re.search(assign.group(2)) is not None:
                derived_guards.add(assign.group(1))

    stack: list[list[str]] = []
    for tag in _IF_CONTROL_RE.finditer(before):
        kw = tag.group(1)
        cond = tag.group(2).strip()
        if kw == "if":
            stack.append([cond])
        elif kw == "elseif" and stack:
            stack[-1].append(cond)
        elif kw == "else" and stack:
            # Keep prior branch conditions on the frame so `{% if _disabled %}...{% else %}<form>` sees `_disabled`.
            pass
        elif kw == "endif" and stack:
            stack.pop()

    helper_res = [re.compile(rf"(?<![.\w]){re.escape(helper)}(?!\w)", re.ASCII) for helper in derived_guards]
    for frame in stack:
        for cond in frame:
            if id_re is not None:
                if id_re.search(cond) is not None:
                    return True
            elif expr in cond:
                return True
            for helper_re in helper_res:
                if helper_re.search(cond) is not None:
                    return True
    return False


def _parse_semver(raw: object) -> tuple[int, int, int] | None:
    text = str(raw).strip()
    if text[:1] in ("v", "V"):
        text = text[1:]
    m = _SEMVER_RE.match(text)
    if m is None:
        return None
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def satisfies_composer_constraint(version: str, constraint: str) -> bool:
    """Evaluate whether a locked Composer version satisfies a standard Composer version constraint."""
    v = _parse_semver(version)
    if v is None:
        return True
    branches = [s.strip() for s in _CONSTRAINT_BRANCH_SPLIT_RE.split(constraint) if s.strip()]
    if not branches:
        return True

    def _branch_ok(branch: str) -> bool:
        parts = [s.strip() for s in _CONSTRAINT_PART_SPLIT_RE.split(branch) if s.strip()]
        for part in parts:
            if part == "*":
                continue
            if part.startswith("^"):
                base = _parse_semver(part[1:])
                if base is None:
                    continue
                if base[0] > 0:
                    upper = (base[0] + 1, 0, 0)
                elif base[1] > 0:
                    upper = (0, base[1] + 1, 0)
                else:
                    upper = (0, 0, base[2] + 1)
                if not (base <= v < upper):
                    return False
                continue
            if part.startswith("~"):
                raw = part[1:]
                base = _parse_semver(raw)
                if base is None:
                    continue
                dots = raw.count(".")
                upper = (base[0], base[1] + 1, 0) if dots >= 2 else (base[0] + 1, 0, 0)
                if not (base <= v < upper):
                    return False
                continue
            op_match = _CONSTRAINT_OP_RE.match(part)
            if op_match is not None:
                op, target_raw = op_match.group(1), op_match.group(2)
                target = _parse_semver(target_raw)
                if target is None:
                    continue
                if op == ">=" and not (v >= target):
                    return False
                if op == "<=" and not (v <= target):
                    return False
                if op == ">" and not (v > target):
                    return False
                if op == "<" and not (v < target):
                    return False
                if op in ("==", "=") and not (v == target):
                    return False
                continue
            exact = _parse_semver(part)
            if exact is not None and v != exact:
                return False
        return True

    return any(_branch_ok(branch) for branch in branches)


def check_recipe_contracts(
    kit: Mapping[str, Mapping[str, Any]],
    *,
    locked_composer: Mapping[str, str] | None = None,
) -> list[str]:
    """Validate contracts across a kit.

    ``kit`` maps each recipe name to ``{"manifest": ..., "files": {"<appPath>": "<content>"}, "readme": "<content|None>"}``.
    Optional ``locked_composer`` maps Composer package name to locked version from ``test-host/composer.lock``.
    """
    problems: list[str] = []

    # 1. Index every component, template, Stimulus controller, and PHP namespace -> owning recipe
    components: dict[str, dict[str, Any]] = {}
    template_owners: dict[str, str] = {}
    controller_owners: dict[str, str] = {}
    php_ns_owners: dict[str, str] = {}
    for recipe_name, recipe in kit.items():
        for app_path, content in recipe["files"].items():
            if app_path.startswith("templates/") and app_path.endswith(".html.twig"):
                template_owners[app_path[len("templates/") :]] = recipe_name
            if app_path.startswith("assets/controllers/") and app_path.endswith("_controller.js"):
                ctrl_base = app_path.rsplit("/", 1)[-1]
                controller_owners[ctrl_base[: -len("_controller.js")].replace("_", "-")] = recipe_name
            if app_path.endswith(".php"):
                ns_match = _PHP_NS_DECL_RE.search(content)
                if ns_match is not None:
                    php_ns_owners[ns_match.group(1)] = recipe_name
            comp_name = _component_name_from_template_path(app_path)
            if comp_name is not None:
                components[comp_name] = {
                    "recipe": recipe_name,
                    "schema": parse_component_schema(content),
                    "app_path": app_path,
                }

    def _validate_tag_attrs(
        where: str,
        tag: Mapping[str, Any],
        allowlists: Mapping[str, list[str]] | None,
        *,
        is_readme: bool = False,
    ) -> None:
        info = components.get(tag["name"])
        if info is None:
            return
        schema = info["schema"]
        for attr in _parse_tag_attrs(tag["raw_attrs"]):
            prop_def = schema["props"].get(attr["name"])
            allowed = _allowed_values_for(schema, attr["name"])
            if not attr["bound"]:
                if prop_def is not None and prop_def["is_boolean"] and attr["value"] in ("true", "false"):
                    problems.append(
                        f'{where}: <twig:{tag["name"]} {attr["name"]}="{attr["value"]}"> passes a string to a boolean prop; '
                        f'use :{attr["name"]}="{attr["value"]}"'
                    )
                    continue
                if is_readme and "|" in attr["value"]:
                    continue
                if (
                    allowed is not None
                    and "{{" not in attr["value"]
                    and "{%" not in attr["value"]
                    and attr["value"] not in allowed
                ):
                    problems.append(
                        f'{where}: <twig:{tag["name"]} {attr["name"]}="{attr["value"]}"> is not a valid value '
                        f'(expected one of: {", ".join(allowed)})'
                    )
            elif allowed is not None and allowlists is not None:
                ref = attr["value"].strip()
                values = allowlists.get(ref)
                if values is not None:
                    bad = [v for v in values if v not in allowed]
                    if bad:
                        problems.append(
                            f'{where}: <twig:{tag["name"]} :{attr["name"]}="{ref}"> forwards unsupported value(s) '
                            f'[{", ".join(bad)}] (expected one of: {", ".join(allowed)})'
                        )

    for recipe_name, recipe in kit.items():
        manifest = recipe["manifest"]
        deps = manifest.get("dependencies") or {}
        recipe_deps = set(deps.get("recipe") or ())
        composer_deps: list[str] = list(deps.get("composer") or ())
        needed_recipes: set[str] = set()
        needed_composer: set[str] = set()

        for app_path, content in recipe["files"].items():
            where = f"{recipe_name}/{app_path}"
            if app_path.endswith(".php"):
                if _AS_LIVE_COMPONENT_RE.search(content) is not None:
                    needed_composer.add("symfony/ux-live-component")
                for ns_ref in _PHP_NS_REF_RE.finditer(content):
                    owner = php_ns_owners.get(ns_ref.group(1))
                    if owner is not None and owner != recipe_name and (recipe_name, owner) not in _OPTIONAL_SOFT_RECIPE_REFS:
                        needed_recipes.add(owner)
                continue
            if app_path.endswith(".js"):
                js = _strip_js_comments(content)
                for match in _DYNAMIC_QUERY_SELECTOR_RE.finditer(js):
                    problems.append(
                        f"{where}: calls querySelector({match.group(1)}) on a dynamic Stimulus value "
                        "(vulnerable to duplicate-selector DOM clobbering); use querySelectorAll(...) and fail closed "
                        "unless matches.length === 1, or use a scoped Stimulus target"
                    )
                continue
            if not app_path.endswith(".twig"):
                continue

            clean = strip_twig_comments(content)
            allowlists = _extract_allowlists(clean)

            # Direct component dependencies + prop/CVA enum validation
            tags = extract_twig_component_tags(content)
            for tag in tags:
                owner_info = components.get(tag["name"])
                owner = owner_info["recipe"] if owner_info is not None else None
                if owner is not None and owner != recipe_name:
                    needed_recipes.add(owner)
                _validate_tag_attrs(where, tag, allowlists)

            # Direct filter / helper / icon / template / controller / form-theme dependencies
            if _SAFE_ATTR_OR_URL_RE.search(clean) is not None and recipe_name != "attributes":
                needed_recipes.add("attributes")
            if _FORM_LAYOUT_RE.search(clean) is not None and recipe_name != "form-theme":
                needed_recipes.add("form-theme")
            for tmpl_match in _TWIG_TEMPLATE_REF_RE.finditer(clean):
                owner = template_owners.get(tmpl_match.group(1))
                if owner is not None and owner != recipe_name and (recipe_name, owner) not in _OPTIONAL_SOFT_RECIPE_REFS:
                    needed_recipes.add(owner)
            for ctrl_match in _UXOR_CTRL_IDENT_RE.finditer(clean):
                owner = controller_owners.get(ctrl_match.group(1))
                if owner is not None and owner != recipe_name and (recipe_name, owner) not in _OPTIONAL_SOFT_RECIPE_REFS:
                    needed_recipes.add(owner)
            if _UX_ICON_RE.search(clean) is not None:
                needed_composer.add("symfony/ux-icons")
            if _CVA_START_RE.search(clean) is not None:
                needed_composer.add("twig/html-extra")
                needed_composer.add("twig/extra-bundle")
            if _TAILWIND_FILTER_RE.search(clean) is not None:
                needed_composer.add("tales-from-a-dev/twig-tailwind-extra")
            if app_path.startswith("templates/components/") and (_PROPS_OPEN_RE.search(clean) is not None or bool(tags)):
                needed_composer.add("symfony/ux-twig-component")

            # Structural template anti-patterns
            if _TURBO_TEMPORARY_RE.search(clean) is not None:
                problems.append(
                    f"{where}: do not use data-turbo-temporary in recipe templates (Turbo 8 removes it from the live "
                    'page on promoted frames while caching the earlier copy; use data-controller="uxor-ephemeral" from turbo)'
                )
            if _LOGOUT_FN_RE.search(clean) is not None:
                problems.append(
                    f"{where}: do not use logout_path() or logout_url() (appends CSRF token in URL query string); "
                    "use path('app_logout') with a POST form"
                )

            # Every POST <form> in a recipe template must bind action to a value validated with uxor_safe_url('same_origin', null)
            for form_tag in _extract_html_opening_tags(clean, "form"):
                if _POST_METHOD_RE.search(form_tag["tag"]) is None:
                    continue
                action_match = _ACTION_ATTR_RE.search(form_tag["tag"])
                if action_match is not None:
                    action_raw = (
                        action_match.group(1) if action_match.group(1) is not None else (action_match.group(2) or "")
                    ).strip()
                else:
                    action_raw = ""
                expr_match = _TWIG_PRINT_ONLY_RE.match(action_raw)
                if expr_match is None:
                    problems.append(
                        f"{where}: POST <form> must bind action to an expression validated with "
                        f"uxor_safe_url('same_origin', null) (got {dumps_strict_json(action_raw)})"
                    )
                    continue
                expr = expr_match.group(1).strip()
                safe = _SAME_ORIGIN_RE.search(expr) is not None
                if not safe and _IDENT_ONLY_RE.match(expr) is not None:
                    before = clean[: form_tag["start"]]
                    assign_re = re.compile(rf"\{{%-?\s*set\s+{re.escape(expr)}\s*=([\s\S]*?)-?%\}}", re.ASCII)
                    last_rhs: str | None = None
                    for assign in assign_re.finditer(before):
                        last_rhs = assign.group(1)
                    if last_rhs is not None and _SAME_ORIGIN_RE.search(last_rhs) is not None:
                        safe = True
                if not safe:
                    problems.append(
                        f'{where}: POST <form action="{{{{ {expr} }}}}"> must sanitize its action with '
                        "uxor_safe_url('same_origin', null) so cross-origin, scheme-relative, and backslash actions "
                        "omit both form and token"
                    )
                elif not _has_enclosing_action_guard(clean, form_tag["start"], expr):
                    problems.append(
                        f'{where}: POST <form action="{{{{ {expr} }}}}"> must sit inside an enclosing Twig '
                        f'{{% if %}} guard checking "{expr}" so rejected or null actions omit both <form> and hidden CSRF token'
                    )

            # CopyButton literal `value` stays in DOM/Turbo snapshots; secrets and capability URLs must use `target` inside an ephemeral container
            for tag in tags:
                _check_copy_button_value(where, tag, problems)

            # Ephemeral containers and plaintext secrets must never sit on or inside an ARIA live region
            live_regions = [
                *_extract_live_region_elements(clean),
                *(
                    {
                        "open_tag": f"<twig:{el['name']}{el['raw_attrs']}>",
                        "body": el["body"],
                        "marker": f"<twig:{el['name']}>",
                    }
                    for el in _extract_twig_component_elements(clean)
                    if el["name"] in LIVE_REGION_COMPONENTS
                ),
            ]
            for live in live_regions:
                live_html = f"{live['open_tag']}\n{live['body']}"
                for ctrl_match in _DATA_CONTROLLER_RE.finditer(live_html):
                    controllers = ctrl_match.group(1) if ctrl_match.group(1) is not None else (ctrl_match.group(2) or "")
                    if _UXOR_EPHEMERAL_RE.search(controllers) is not None:
                        problems.append(
                            f"{where}: ARIA live region ({live['marker']}) must not wrap "
                            'data-controller="uxor-ephemeral" (assistive technology can announce one-time secrets '
                            "automatically); use a labelled non-live region with a separate non-secret status node"
                        )
                        break
                for expr in _extract_twig_output_expressions(live["body"]):
                    flagged_ident = _find_ephemeral_twig_identifier(expr)
                    if flagged_ident is not None:
                        problems.append(
                            f'{where}: ARIA live region ({live["marker"]}) outputs secret-like expression "{flagged_ident}" '
                            "(assistive technology can announce credentials automatically); move the secret outside the live region"
                        )

            # Shadowed outer props inside nested <twig:Child> bodies/blocks
            self_comp_name = _component_name_from_template_path(app_path)
            outer_schema = components[self_comp_name]["schema"] if (self_comp_name and self_comp_name in components) else None
            if outer_schema is not None and outer_schema["props"]:
                for elem in _extract_twig_component_elements(clean):
                    child_info = components.get(elem["name"])
                    child_schema = child_info["schema"] if child_info is not None else None
                    if child_schema is None or not child_schema["props"]:
                        continue
                    passed_attrs = {a["name"] for a in _parse_tag_attrs(elem["raw_attrs"])}
                    expr_chunks: list[str] = [
                        em.group(1) if em.group(1) is not None else em.group(2)
                        for em in _TWIG_EXPR_CHUNK_RE.finditer(elem["body"])
                    ]
                    for nested_tag in extract_twig_component_tags(elem["body"]):
                        for attr in _parse_tag_attrs(nested_tag["raw_attrs"]):
                            if attr["bound"] and attr["value"]:
                                expr_chunks.append(attr["value"])
                    stripped_exprs = strip_quoted_strings(" ".join(expr_chunks))
                    for prop_name in child_schema["props"]:
                        if prop_name not in outer_schema["props"] or prop_name in passed_attrs:
                            continue
                        if re.search(rf"(?<![.\w:]){re.escape(prop_name)}(?!\w|\s*:)", stripped_exprs, re.ASCII) is not None:
                            problems.append(
                                f'{where}: references outer prop "{prop_name}" inside <twig:{elem["name"]}>, '
                                f'which declares its own "{prop_name}" prop (shadowing the outer value); '
                                f"pass :{prop_name} through or alias it before <twig:{elem['name']}>"
                            )

            # Duplicate form_errors(form) alongside form_widget(form) on the same branch
            if _FORM_ERRORS_RE.search(clean) is not None and _FORM_WIDGET_RE.search(clean) is not None:
                between = _FORM_ERRORS_TO_WIDGET_RE.search(clean)
                if between is not None and _ELSE_OR_ELSEIF_RE.search(between.group(1)) is None:
                    problems.append(
                        f"{where}: calls form_errors(form) alongside form_widget(form) in the same branch; "
                        "form_widget(form) already renders root form errors via form/uxor_layout.html.twig"
                    )

        for dep in sorted(needed_recipes):
            if dep not in recipe_deps:
                problems.append(f'{recipe_name}/manifest.json: missing direct recipe dependency "{dep}"')
        for pkg in sorted(needed_composer):
            if not _has_composer_pkg(composer_deps, pkg):
                problems.append(f'{recipe_name}/manifest.json: missing direct composer dependency "{pkg}"')
        if locked_composer is not None:
            for entry in composer_deps:
                colon = entry.find(":")
                if colon == -1:
                    continue
                pkg = entry[:colon]
                constraint = entry[colon + 1 :].strip()
                locked = locked_composer.get(pkg)
                if locked and not satisfies_composer_constraint(locked, constraint):
                    problems.append(
                        f'{recipe_name}/manifest.json: composer constraint "{entry}" excludes test-host locked version {locked}'
                    )

        # README Twig fence checks
        readme = recipe.get("readme")
        if readme:
            for idx, fence in enumerate(_extract_markdown_fences(readme)):
                if fence["lang"] != "twig":
                    continue
                where = f"{recipe_name}/README.md#fence-{idx + 1}"
                clean = strip_twig_comments(fence["body"])
                for tag in extract_twig_component_tags(fence["body"]):
                    _validate_tag_attrs(where, tag, None, is_readme=True)
                    _check_copy_button_value(where, tag, problems)
                if _EXTENDS_LAYOUTS_RE.search(clean) is not None and _APP_FLASHES_RE.search(clean) is not None:
                    problems.append(
                        f"{where}: uses app.flashes inside a template extending layouts/*; "
                        "layouts/base.html.twig drains app.flashes into toasts before the page body renders"
                    )
                if _LOGOUT_FN_RE.search(clean) is not None:
                    problems.append(
                        f"{where}: uses logout_path() or logout_url() (leaks CSRF token in query string); "
                        "use path('app_logout') with a POST form"
                    )

    return problems


def load_locked_composer_versions(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, str]:
    """Load locked Composer package versions from ``test-host/composer.lock`` (if present)."""
    lock_path = Path(root) / "test-host" / "composer.lock"
    if not lock_path.exists() or lock_path.is_symlink() or not lock_path.is_file():
        return {}
    lock = load_strict_json(lock_path)
    versions: dict[str, str] = {}
    for section in ("packages", "packages-dev"):
        entries = lock.get(section) or ()
        for pkg in entries:
            if not isinstance(pkg, dict):
                continue
            name = pkg.get("name")
            version = pkg.get("version")
            if isinstance(name, str) and name and version is not None and not isinstance(version, bool) and str(version):
                versions[name] = str(version)
    return versions


def _read_contract_file(path: Path, app_path: str) -> str:
    if app_path.endswith((".twig", ".php", ".js")):
        return read_utf8(path)
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read()


def load_kit_contracts(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, dict[str, Any]]:
    """Load every recipe's manifest, copy-files, and README from ``root``."""
    root_path = Path(root)
    kit: dict[str, dict[str, Any]] = {}
    for recipe in list_recipes(root_path):
        manifest = load_strict_json(root_path / recipe / "manifest.json")
        files: dict[str, str] = {}
        for source, destination in (manifest.get("copy-files") or {}).items():
            from_path = root_path / recipe / source
            if from_path.exists() and not from_path.is_symlink() and from_path.is_dir():
                for rel in walk_files(
                    from_path,
                    "",
                    lambda _path, _name: True,
                    skip_dot_dirs=True,
                    skip_dot_files=True,
                ):
                    app_path = posixpath.normpath(posixpath.join(destination, rel))
                    files[app_path] = _read_contract_file(from_path / rel, app_path)
        readme_path = root_path / recipe / "README.md"
        readme = (
            read_utf8(readme_path)
            if readme_path.exists() and not readme_path.is_symlink() and readme_path.is_file()
            else None
        )
        kit[recipe] = {"manifest": manifest, "files": files, "readme": readme}
    return kit


def main() -> int:
    problems = check_recipe_contracts(
        load_kit_contracts(REPO_ROOT),
        locked_composer=load_locked_composer_versions(REPO_ROOT),
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(
        f"recipe-contracts: {len(list_recipes(REPO_ROOT))} recipes checked, "
        "all manifest dependencies, component props, and template contracts valid"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
