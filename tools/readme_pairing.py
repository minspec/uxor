#!/usr/bin/env python3
"""A change to a recipe's public documented surface changes its README too.

A recipe is a top-level directory holding a manifest.json; its code is every file under it except
README.md and tests/. Over the branch's changes since its base (the commit CI's Changes job compares
with: where the branch left dev), each recipe whose public surface changed must have its README.md
changed, or be waived by a trailer in the last paragraph of a commit message in the range:

  Docs-waiver: <recipe> <reason>

Public surface changes are:
- manifest.json added, modified, or deleted;
- any non-test file under the recipe added, deleted, or renamed;
- in Twig templates (templates/**/*.twig): changes to {% props %}, {% block %} names, data-controller or
  data-action attributes, data-uxor-*-(value|target|outlet|param|class) attributes, <form> attributes/guards,
  CSRF tokens/hidden inputs/guards, or uxor_safe_url / uxor_safe_attributes contracts;
- in Stimulus controllers (assets/controllers/*.js): changes to static values, targets, outlets, classes,
  dispatched custom event names (this.dispatch / new CustomEvent), or public controller method/member signatures;
- in shared JS modules (assets/lib/*.js): changes to exported declarations and exported class public members;
- in PHP (src/**/*.php): changes to namespace-qualified class/interface/trait/enum declarations, public signatures
  (including implicit-public methods/constants, properties, enum cases, top-level functions/constants), PHP attributes
  (#[AsTwigComponent], #[AsLiveComponent], #[LiveProp], #[LiveAction], #[Route], ...), or Twig filter/function/test
  registrations (extracted via PHP's real tokenizer in tools/php-surface.php);
- any unclassified recipe file (outside the explicitly recognized internal-exempt paths such as assets/styles/*.css)
  or any parser/extractor failure fails closed and requires README pairing or a Docs-waiver.

Pure internal styling tweaks, private JS helpers, internal Twig rendering bugfixes, PHP method body fixes, and CSS
tweaks under assets/styles/*.css that leave the public surface intact pass without a waiver.

The reason must not be empty and the recipe must exist. Every accepted waiver is printed, and listed in
$GITHUB_STEP_SUMMARY when it is set. The changes are `git diff <base> HEAD`, as the Changes job reads them, so a
merge that only brings the base in adds nothing; the waivers are read from `git log <base>..HEAD`. With no base
(a push to main or dev, a run by hand, or --base ''), nothing is compared.

Usage:
  python3 -I -B tools/readme_pairing.py                # since where HEAD left origin/dev (none on main or dev), as CI computes it
  python3 -I -B tools/readme_pairing.py --base <ref>   # since <ref>
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.js_ast import (  # noqa: E402
    extract_controller_surface,
    extract_js_surface,
    extract_module_exports_surface,
)
from tools.lib.kit import loads_strict_json  # noqa: E402

_WAIVER_KEY_RE = re.compile(r"^docs-waiver[ \t]*:(.*)\Z", re.IGNORECASE)
_HOW = 'Update the README, or add "Docs-waiver: <recipe> <reason>" to the last paragraph of a commit message in the range.'
PHP_SURFACE_SCRIPT = Path(__file__).resolve().parent / "php-surface.php"

_TRAILING_SPACE_RE = re.compile(r"\s+\Z")
_PARAGRAPH_SPLIT_RE = re.compile(r"\n[ \t]*\n")
_WAIVER_VALUE_RE = re.compile(r"^(\S*)\s*(.*)\Z")
_WHITESPACE_RUN_RE = re.compile(r"\s+")
_PROPS_DOC_LINE_RE = re.compile(r"^[ \t]*##.*$", re.MULTILINE)
_TWIG_STRINGS_RE = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*\"""" )
_TWIG_VAR_RE = re.compile(r"(?<![.\w])([A-Za-z_]\w*)\b", re.ASCII)
_HTML_ATTR_NAME_RE = re.compile(r"[:@A-Za-z_][A-Za-z0-9_.:-]*", re.ASCII)
_EDGE_DASH_RE = re.compile(r"^-|-\Z")
_HASH_DATA_CONTROLLER_RE = re.compile(r"""(['"])data-controller\1\s*:\s*""", re.IGNORECASE | re.ASCII)
_HASH_DATA_ACTION_RE = re.compile(r"""(['"])data-action\1\s*:\s*""", re.IGNORECASE | re.ASCII)
_HASH_UXOR_ATTR_RE = re.compile(
    r"""(['"])(data-uxor-[a-z0-9-]+-(?:value|target|outlet|param|class))\1\s*:\s*""",
    re.IGNORECASE | re.ASCII,
)
_UXOR_SAFE_FILTER_RE = re.compile(r"\|\s*(uxor_safe_(?:url|attributes))\b", re.ASCII)
_CSRF_TOKEN_CALL_RE = re.compile(r"\bcsrf_token\s*\(", re.ASCII)
_PROPS_TAG_INNER_RE = re.compile(r"^props\b([\s\S]*)\Z", re.ASCII)
_BLOCK_TAG_RE = re.compile(r"^block\s+([A-Za-z_]\w*)\b", re.ASCII)
_IF_TAG_RE = re.compile(r"^if\b", re.ASCII)
_ELSEIF_TAG_RE = re.compile(r"^elseif\b", re.ASCII)
_ELSE_TAG_RE = re.compile(r"^else\b", re.ASCII)
_ENDIF_TAG_RE = re.compile(r"^endif\b", re.ASCII)
_FOR_TAG_RE = re.compile(r"^for\b", re.ASCII)
_ENDFOR_TAG_RE = re.compile(r"^endfor\b", re.ASCII)
_SET_TAG_RE = re.compile(r"^set\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*=\s*([\s\S]+)\Z", re.ASCII)
_UXOR_SAFE_ANY_RE = re.compile(r"\buxor_safe_(?:url|attributes)\b", re.ASCII)
_PROPS_PEEK_RE = re.compile(r"^props\b", re.ASCII)
_HTML_TAG_NAME_RE = re.compile(r"<([A-Za-z][A-Za-z0-9_:-]*)(?=[\s/>{]|\Z)", re.ASCII)
_UXOR_DATA_ATTR_RE = re.compile(r"^data-uxor-[a-z0-9-]+-(?:value|target|outlet|param|class)\Z", re.ASCII)
_CSRF_HINT_RE = re.compile(r"csrf|token", re.IGNORECASE | re.ASCII)
_RECIPE_README_RE = re.compile(r"^[^/]+/README\.md\Z")
_RECIPE_MANIFEST_RE = re.compile(r"^([^/]+)/manifest\.json\Z")

TWIG_KEYWORDS: frozenset[str] = frozenset(
    {
        "and",
        "or",
        "not",
        "is",
        "in",
        "true",
        "false",
        "null",
        "none",
        "empty",
        "defined",
        "same",
        "as",
        "if",
        "else",
        "elseif",
        "for",
        "set",
        "with",
        "only",
        "by",
        "matches",
        "starts",
        "ends",
        "b-and",
        "b-or",
        "b-xor",
        "divisible",
        "even",
        "odd",
        "iterable",
        "constant",
        "loop",
    }
)

FORM_SECURITY_ATTRS: frozenset[str] = frozenset(
    {
        "action",
        "method",
        "enctype",
        "target",
        "novalidate",
        "accept-charset",
        "rel",
        "data-controller",
        "data-action",
    }
)


def _normalize_space(text: str) -> str:
    return _WHITESPACE_RUN_RE.sub(" ", text).strip()


def _strip_edge_dashes(text: str) -> str:
    return _EDGE_DASH_RE.sub("", text).strip()


def waiver_lines(message: str) -> list[str]:
    """The waivers of one commit message: the `Docs-waiver:` lines of its last paragraph (its trailers)."""
    paragraphs = _PARAGRAPH_SPLIT_RE.split(_TRAILING_SPACE_RE.sub("", message))
    out: list[str] = []
    for line in paragraphs[-1].split("\n"):
        match = _WAIVER_KEY_RE.match(line)
        if match is not None:
            out.append(match.group(1).strip())
    return out


def parse_waivers(commits: Sequence[Mapping[str, str]], recipes: set[str] | frozenset[str]) -> dict[str, list[Any]]:
    """The waivers of the range: ``{"waivers": [{"sha", "recipe", "reason"}], "problems": [message]}``."""
    waivers: list[dict[str, str]] = []
    problems: list[str] = []
    for commit in commits:
        sha = commit["sha"]
        message = commit["message"]
        for value in waiver_lines(message):
            match = _WAIVER_VALUE_RE.match(value)
            recipe = match.group(1) if match is not None else ""
            reason = match.group(2) if match is not None else ""
            where = f"Docs-waiver in {sha[:7]}"
            if recipe == "":
                problems.append(f'{where}: no recipe and no reason; write "Docs-waiver: <recipe> <reason>".')
            elif recipe not in recipes:
                problems.append(f'{where}: "{recipe}" is not a recipe (a top-level directory with a manifest.json).')
            elif reason.strip() == "":
                problems.append(
                    f'{where}: {recipe} has no reason; write "Docs-waiver: {recipe} <why its README needs no change>".'
                )
            else:
                waivers.append({"sha": sha, "recipe": recipe, "reason": reason.strip()})
    return {"waivers": waivers, "problems": problems}


def recipe_code(path: str, recipes: set[str] | frozenset[str]) -> str | None:
    """The recipe a path belongs to as code, or ``None``: ``README.md`` and ``tests/`` are not code."""
    parts = path.split("/")
    if len(parts) < 2 or parts[0] not in recipes:
        return None
    inside = "/".join(parts[1:])
    return None if inside == "README.md" or inside.startswith("tests/") else parts[0]


def _read_until_top_level(source: str, start: int, stop_chars: Iterable[str]) -> tuple[str, int]:
    stops = set(stop_chars)
    paren = 0
    bracket = 0
    brace = 0
    quote: str | None = None
    i = start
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
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if paren == 0 and bracket == 0 and brace == 0 and ch in stops:
            return source[start:i], i
        if ch == "(":
            paren += 1
        elif ch == ")" and paren > 0:
            paren -= 1
        elif ch == "[":
            bracket += 1
        elif ch == "]" and bracket > 0:
            bracket -= 1
        elif ch == "{":
            brace += 1
        elif ch == "}" and brace > 0:
            brace -= 1
        i += 1
    return source[start:], length


def _read_balanced_delim(source: str, open_index: int, open_char: str, close_char: str) -> tuple[str, int]:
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
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == open_char:
            depth += 1
        elif ch == close_char:
            depth -= 1
            if depth == 0:
                return source[open_index : i + 1], i + 1
        i += 1
    raise SyntaxError(f"Unclosed delimiter '{open_char}'")


# --- Twig validation and public-surface extraction ---


def _scan_twig_delimiter_end(source: str, start: int, close_seq: str, is_props_tag: bool = False) -> int:
    i = start + 2
    length = len(source)
    quote: str | None = None
    line_start = False
    brace_depth = 0
    while i < length:
        ch = source[i]
        if quote is None:
            if is_props_tag and line_start and ch == "#" and i + 1 < length and source[i + 1] == "#":
                while i < length and source[i] != "\n":
                    i += 1
                line_start = True
                continue
            if brace_depth == 0 and source.startswith(close_seq, i):
                return i + 2
            if ch == "{":
                brace_depth += 1
                line_start = False
                i += 1
                continue
            if ch == "}" and brace_depth > 0:
                brace_depth -= 1
                line_start = False
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
                line_start = False
                i += 1
                continue
            if ch == "\n":
                line_start = True
            elif ch not in (" ", "\t", "\r"):
                line_start = False
            i += 1
        else:
            if ch == "\\":
                i += 2
                continue
            if quote == '"' and ch == "#" and i + 1 < length and source[i + 1] == "{":
                i += 2
                depth = 1
                inner_quote: str | None = None
                while i < length and depth > 0:
                    ic = source[i]
                    if inner_quote is not None:
                        if ic == "\\":
                            i += 2
                            continue
                        if ic == inner_quote:
                            inner_quote = None
                        i += 1
                        continue
                    if ic in ("'", '"'):
                        inner_quote = ic
                    elif ic == "{":
                        depth += 1
                    elif ic == "}":
                        depth -= 1
                    i += 1
                if depth != 0:
                    raise SyntaxError("Unclosed string interpolation in Twig expression")
                continue
            if ch == quote:
                quote = None
            i += 1
    raise SyntaxError(f"Unclosed Twig delimiter (expected {close_seq})")


def _validate_twig_expr(expr: str, is_props: bool = False) -> None:
    text = _PROPS_DOC_LINE_RE.sub("", expr) if is_props else expr
    stack: list[tuple[str, str | None]] = []
    close_for = {"(": ")", "[": "]", "{": "}"}
    quote: str | None = None
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if quote == '"' and ch == "#" and i + 1 < length and text[i + 1] == "{":
                stack.append(("}", '"'))
                quote = None
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in close_for:
            stack.append((close_for[ch], None))
        elif ch in (")", "]", "}"):
            if not stack or stack[-1][0] != ch:
                raise SyntaxError(f"Unbalanced '{ch}' in Twig expression")
            _, resume_quote = stack.pop()
            if resume_quote is not None:
                quote = resume_quote
        i += 1
    if quote is not None:
        raise SyntaxError("Unterminated string literal in Twig expression")
    if stack:
        raise SyntaxError(f"Unclosed delimiter in Twig expression (expected '{stack[-1][0]}')")


def _extract_twig_vars(expr: str) -> set[str]:
    no_strings = _TWIG_STRINGS_RE.sub(" ", expr)
    found: set[str] = set()
    for match in _TWIG_VAR_RE.finditer(no_strings):
        name = match.group(1)
        if name.lower() not in TWIG_KEYWORDS:
            found.add(name)
    return found


def _scan_html_tag_body(source: str, body_start: int) -> tuple[str, int]:
    i = body_start
    length = len(source)
    quote: str | None = None
    while i < length:
        if source.startswith("{#", i):
            close = source.find("#}", i + 2)
            if close == -1:
                raise SyntaxError("Unclosed Twig comment inside HTML tag")
            i = close + 2
            continue
        if source.startswith("{%", i):
            i = _scan_twig_delimiter_end(source, i, "%}", False)
            continue
        if source.startswith("{{", i):
            i = _scan_twig_delimiter_end(source, i, "}}", False)
            continue
        ch = source[i]
        if quote is not None:
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            continue
        if ch == ">":
            return source[body_start:i], i + 1
        i += 1
    raise SyntaxError("Unterminated quoted attribute in HTML tag" if quote is not None else "Unclosed HTML opening tag")


def _parse_html_tag_attributes(body: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    attrs: list[tuple[str, str | None]] = []
    twig_parts: list[str] = []
    i = 0
    length = len(body)

    while i < length:
        while i < length and body[i].isspace():
            i += 1
        if i >= length:
            break
        if body[i] == "/" and (i + 1 >= length or body[i + 1].isspace()):
            i += 1
            continue
        if body.startswith("{#", i):
            close = body.find("#}", i + 2)
            if close == -1:
                raise SyntaxError("Unclosed Twig comment inside HTML tag")
            i = close + 2
            continue
        if body.startswith("{%", i):
            end = _scan_twig_delimiter_end(body, i, "%}", False)
            inner = _strip_edge_dashes(body[i + 2 : end - 2])
            _validate_twig_expr(inner, False)
            twig_parts.append(_normalize_space(inner))
            i = end
            continue
        if body.startswith("{{", i):
            end = _scan_twig_delimiter_end(body, i, "}}", False)
            inner = _strip_edge_dashes(body[i + 2 : end - 2])
            _validate_twig_expr(inner, False)
            twig_parts.append(f"{{{{ {_normalize_space(inner)} }}}}")
            i = end
            continue

        name_match = _HTML_ATTR_NAME_RE.match(body, i)
        if name_match is None:
            i += 1
            continue
        name = name_match.group(0).lower()
        i = name_match.end()
        while i < length and body[i].isspace():
            i += 1
        value: str | None = None
        if i < length and body[i] == "=":
            i += 1
            while i < length and body[i].isspace():
                i += 1
            if i < length and body[i] in ('"', "'"):
                q = body[i]
                i += 1
                val_start = i
                while i < length:
                    if body.startswith("{{", i):
                        i = _scan_twig_delimiter_end(body, i, "}}", False)
                        continue
                    if body.startswith("{%", i):
                        i = _scan_twig_delimiter_end(body, i, "%}", False)
                        continue
                    if body[i] == q:
                        break
                    i += 1
                if i >= length:
                    raise SyntaxError("Unterminated quoted attribute value")
                value = body[val_start:i]
                i += 1
            else:
                val_start = i
                while i < length and not (body[i].isspace() or body[i] == ">"):
                    if body.startswith("{{", i):
                        i = _scan_twig_delimiter_end(body, i, "}}", False)
                        continue
                    if body.startswith("{%", i):
                        i = _scan_twig_delimiter_end(body, i, "%}", False)
                        continue
                    i += 1
                value = body[val_start:i]
        attrs.append((name, value))

    return attrs, twig_parts


def _format_guard_stack(control_stack: Sequence[Mapping[str, Any]]) -> str:
    parts: list[str] = []
    for frame in control_stack:
        if frame["kind"] != "if":
            continue
        if frame["in_else"]:
            parts.append(f"else({' || '.join(frame['prev_conds'])})")
        elif frame["prev_conds"]:
            parts.append(f"elseif({frame['cond']};!{'||'.join(frame['prev_conds'])})")
        else:
            parts.append(f"if({frame['cond']})")
    return " && ".join(parts)


def _for_each_twig_in_attr(
    value: str,
    *,
    on_print: Callable[[str], None] | None = None,
    on_tag: Callable[[str], None] | None = None,
) -> None:
    i = 0
    length = len(value)
    while i < length:
        if value.startswith("{#", i):
            close = value.find("#}", i + 2)
            if close == -1:
                raise SyntaxError("Unclosed Twig comment inside attribute")
            i = close + 2
            continue
        if value.startswith("{{", i):
            end = _scan_twig_delimiter_end(value, i, "}}", False)
            inner = _strip_edge_dashes(value[i + 2 : end - 2])
            if on_print is not None:
                on_print(inner)
            i = end
            continue
        if value.startswith("{%", i):
            end = _scan_twig_delimiter_end(value, i, "%}", False)
            inner = _strip_edge_dashes(value[i + 2 : end - 2])
            if on_tag is not None:
                on_tag(inner)
            i = end
            continue
        i += 1


def _collect_twig_expr_contracts(
    expr: str,
    *,
    controllers: list[str],
    actions: list[str],
    uxor_attrs: list[str],
    safe_filters: list[str],
    csrf_calls: list[str],
) -> None:
    for match in _HASH_DATA_CONTROLLER_RE.finditer(expr):
        val, _ = _read_until_top_level(expr, match.end(), (",", "}"))
        controllers.append(f"hash:{_normalize_space(val)}")
    for match in _HASH_DATA_ACTION_RE.finditer(expr):
        val, _ = _read_until_top_level(expr, match.end(), (",", "}"))
        actions.append(f"hash:{_normalize_space(val)}")
    for match in _HASH_UXOR_ATTR_RE.finditer(expr):
        name = match.group(2).lower()
        val, _ = _read_until_top_level(expr, match.end(), (",", "}"))
        uxor_attrs.append(f"hash:{name}={_normalize_space(val)}")
    expr_len = len(expr)
    for match in _UXOR_SAFE_FILTER_RE.finditer(expr):
        name = match.group(1)
        cursor = match.end()
        while cursor < expr_len and expr[cursor].isspace():
            cursor += 1
        if cursor < expr_len and expr[cursor] == "(":
            args, _ = _read_balanced_delim(expr, cursor, "(", ")")
            safe_filters.append(f"{name}{_normalize_space(args)}")
        else:
            safe_filters.append(name)
    for match in _CSRF_TOKEN_CALL_RE.finditer(expr):
        paren_start = match.end() - 1
        args, _ = _read_balanced_delim(expr, paren_start, "(", ")")
        csrf_calls.append(f"csrf_token{_normalize_space(args)}")


def extract_twig_surface(source: str) -> dict[str, list[str]]:
    """Extract the public documented surface of a Twig recipe template.

    Throws ``SyntaxError`` on malformed/unclosed Twig or HTML structures so callers fail closed.
    """
    props: list[str] = []
    blocks: set[str] = set()
    controllers: list[str] = []
    actions: list[str] = []
    uxor_attrs: list[str] = []
    safe_filters: list[str] = []
    forms: list[str] = []
    csrf: list[str] = []
    csrf_calls: list[str] = []
    set_assignments: list[tuple[list[str], str]] = []
    form_guard_vars: set[str] = set()
    csrf_guard_vars: set[str] = set()
    control_stack: list[dict[str, Any]] = []

    def _add_vars(target_set: set[str], text: str) -> None:
        target_set.update(_extract_twig_vars(text))

    def _handle_twig_tag(inner: str) -> None:
        normalized = _normalize_space(inner)
        props_match = _PROPS_TAG_INNER_RE.match(inner)
        if props_match is not None:
            _validate_twig_expr(inner, True)
            lines = [_normalize_space(line) for line in props_match.group(1).split("\n")]
            props.append("\n".join(line for line in lines if line))
            return

        _validate_twig_expr(inner, False)

        block_match = _BLOCK_TAG_RE.match(inner)
        if block_match is not None:
            blocks.add(block_match.group(1))

        if _IF_TAG_RE.match(inner) is not None:
            cond = _normalize_space(_IF_TAG_RE.sub("", inner, count=1))
            control_stack.append({"kind": "if", "cond": cond, "prev_conds": [], "in_else": False})
        elif _ELSEIF_TAG_RE.match(inner) is not None:
            top = control_stack[-1] if control_stack else None
            if top is None or top["kind"] != "if" or top["in_else"]:
                raise SyntaxError("Unexpected Twig {% elseif %}")
            top["prev_conds"].append(top["cond"])
            top["cond"] = _normalize_space(_ELSEIF_TAG_RE.sub("", inner, count=1))
        elif _ELSE_TAG_RE.match(inner) is not None:
            top = control_stack[-1] if control_stack else None
            if top is None or top["kind"] not in ("if", "for") or top["in_else"]:
                raise SyntaxError("Unexpected Twig {% else %}")
            if top["kind"] == "if":
                top["prev_conds"].append(top["cond"])
            top["in_else"] = True
        elif _ENDIF_TAG_RE.match(inner) is not None:
            top = control_stack[-1] if control_stack else None
            if top is None or top["kind"] != "if":
                raise SyntaxError("Unexpected Twig {% endif %}")
            control_stack.pop()
        elif _FOR_TAG_RE.match(inner) is not None:
            control_stack.append({"kind": "for", "in_else": False})
        elif _ENDFOR_TAG_RE.match(inner) is not None:
            top = control_stack[-1] if control_stack else None
            if top is None or top["kind"] != "for":
                raise SyntaxError("Unexpected Twig {% endfor %}")
            control_stack.pop()

        set_match = _SET_TAG_RE.match(inner)
        if set_match is not None:
            lhs_list = [name.strip() for name in set_match.group(1).split(",") if name.strip()]
            rhs = _normalize_space(set_match.group(2))
            set_assignments.append((lhs_list, rhs))
            if _UXOR_SAFE_ANY_RE.search(rhs) is not None:
                safe_filters.append(f"set:{','.join(lhs_list)}={rhs}")

        _collect_twig_expr_contracts(
            normalized,
            controllers=controllers,
            actions=actions,
            uxor_attrs=uxor_attrs,
            safe_filters=safe_filters,
            csrf_calls=csrf_calls,
        )

    def _handle_twig_print(inner: str) -> None:
        _validate_twig_expr(inner, False)
        _collect_twig_expr_contracts(
            inner,
            controllers=controllers,
            actions=actions,
            uxor_attrs=uxor_attrs,
            safe_filters=safe_filters,
            csrf_calls=csrf_calls,
        )

    def _handle_attr_tag(inner: str) -> None:
        _validate_twig_expr(inner, False)
        _collect_twig_expr_contracts(
            inner,
            controllers=controllers,
            actions=actions,
            uxor_attrs=uxor_attrs,
            safe_filters=safe_filters,
            csrf_calls=csrf_calls,
        )

    i = 0
    length = len(source)
    while i < length:
        if source.startswith("{#", i):
            close = source.find("#}", i + 2)
            if close == -1:
                raise SyntaxError("Unclosed Twig comment")
            i = close + 2
            continue
        if source.startswith("{%", i):
            peek = source[i + 2 : i + 16]
            if peek.startswith("-"):
                peek = peek[1:]
            is_props = _PROPS_PEEK_RE.match(peek.lstrip()) is not None
            end = _scan_twig_delimiter_end(source, i, "%}", is_props)
            inner = _strip_edge_dashes(source[i + 2 : end - 2])
            _handle_twig_tag(inner)
            i = end
            continue
        if source.startswith("{{", i):
            end = _scan_twig_delimiter_end(source, i, "}}", False)
            inner = _strip_edge_dashes(source[i + 2 : end - 2])
            _handle_twig_print(inner)
            i = end
            continue
        if source[i] == "<" and i + 1 < length and source[i + 1].isascii() and source[i + 1].isalpha():
            tag_name_match = _HTML_TAG_NAME_RE.match(source, i)
            if tag_name_match is not None:
                tag_name = tag_name_match.group(1).lower()
                body, end = _scan_html_tag_body(source, tag_name_match.end())
                attrs, twig_parts = _parse_html_tag_attributes(body)

                for attr_name, attr_val in attrs:
                    if attr_val is not None:
                        _for_each_twig_in_attr(attr_val, on_print=_handle_twig_print, on_tag=_handle_attr_tag)
                    if attr_name == "data-controller" and attr_val is not None:
                        controllers.append(f"attr:{_normalize_space(attr_val)}")
                    elif attr_name == "data-action" and attr_val is not None:
                        actions.append(f"attr:{_normalize_space(attr_val)}")
                    elif _UXOR_DATA_ATTR_RE.match(attr_name) is not None:
                        uxor_attrs.append(
                            f"attr:{attr_name}" if attr_val is None else f"attr:{attr_name}={_normalize_space(attr_val)}"
                        )
                for part in twig_parts:
                    _collect_twig_expr_contracts(
                        part,
                        controllers=controllers,
                        actions=actions,
                        uxor_attrs=uxor_attrs,
                        safe_filters=safe_filters,
                        csrf_calls=csrf_calls,
                    )

                guard = _format_guard_stack(control_stack)
                if tag_name == "form":
                    kept: list[str] = []
                    for attr_name, attr_val in attrs:
                        if (
                            attr_name in FORM_SECURITY_ATTRS
                            or attr_name.startswith("data-turbo")
                            or attr_name.startswith("data-uxor-")
                        ):
                            formatted = attr_name if attr_val is None else f"{attr_name}={_normalize_space(attr_val)}"
                            kept.append(formatted)
                            if attr_val is not None:
                                _for_each_twig_in_attr(
                                    attr_val,
                                    on_print=lambda inner: _add_vars(form_guard_vars, inner),
                                    on_tag=lambda inner: _add_vars(form_guard_vars, inner),
                                )
                    for part in twig_parts:
                        kept.append(f"twig:{part}")
                        _add_vars(form_guard_vars, part)
                    kept.sort()
                    if guard:
                        _add_vars(form_guard_vars, guard)
                    forms.append(f"form[{guard}]<{' '.join(kept)}>")
                elif tag_name == "input":
                    type_val = next((v for k, v in attrs if k == "type"), None)
                    name_val = next((v for k, v in attrs if k == "name"), None)
                    value_val = next((v for k, v in attrs if k == "value"), None)
                    ctrl_val = next((v for k, v in attrs if k == "data-controller"), None)
                    is_hidden = type_val is not None and type_val.strip().lower() == "hidden"
                    is_csrf = _CSRF_HINT_RE.search(f"{name_val or ''} {value_val or ''} {ctrl_val or ''}") is not None
                    if is_hidden or is_csrf:
                        kept = []
                        for attr_name, attr_val in attrs:
                            if (
                                attr_name in ("type", "name", "value", "data-controller", "data-action")
                                or attr_name.startswith("data-uxor-")
                            ):
                                kept.append(
                                    attr_name if attr_val is None else f"{attr_name}={_normalize_space(attr_val)}"
                                )
                        for part in twig_parts:
                            kept.append(f"twig:{part}")
                        kept.sort()
                        summary_str = f"input[{guard}]<{' '.join(kept)}>"
                        if is_hidden:
                            forms.append(summary_str)
                            for item in kept:
                                _add_vars(form_guard_vars, item)
                            if guard:
                                _add_vars(form_guard_vars, guard)
                        if is_csrf:
                            csrf.append(summary_str)
                            for item in kept:
                                _add_vars(csrf_guard_vars, item)
                            if guard:
                                _add_vars(csrf_guard_vars, guard)

                i = end
                continue
        i += 1

    if control_stack:
        raise SyntaxError(f"Unclosed Twig control block ({{% {control_stack[-1]['kind']} %}})")

    def _resolve_tracked_sets(var_set: set[str]) -> list[str]:
        tracked: list[str] = []
        seen: set[int] = set()
        grew = True
        while grew:
            grew = False
            for idx, (lhs_list, rhs) in enumerate(set_assignments):
                if idx in seen:
                    continue
                if any(name in var_set for name in lhs_list):
                    seen.add(idx)
                    tracked.append(f"set:{','.join(lhs_list)}={rhs}")
                    before_size = len(var_set)
                    _add_vars(var_set, rhs)
                    if len(var_set) > before_size:
                        grew = True
        return tracked

    forms.extend(_resolve_tracked_sets(form_guard_vars))
    for call in csrf_calls:
        csrf.append(call)
        _add_vars(csrf_guard_vars, call)
    csrf.extend(_resolve_tracked_sets(csrf_guard_vars))

    controllers.sort()
    actions.sort()
    uxor_attrs.sort()
    safe_filters.sort()
    forms.sort()
    csrf.sort()

    return {
        "props": props,
        "blocks": sorted(blocks),
        "controllers": controllers,
        "actions": actions,
        "uxor_attrs": uxor_attrs,
        "safe_filters": safe_filters,
        "forms": forms,
        "csrf": csrf,
    }


def extract_php_surface(source: str) -> dict[str, list[str]]:
    """Extract the public documented surface of a PHP recipe source file via ``tools/php-surface.php``."""
    if not source.strip():
        return {"declarations": [], "attributes": [], "publicSignatures": [], "twigRegistrations": []}
    php = os.environ.get("PHP_BINARY") or "php"
    completed = subprocess.run(
        [php, str(PHP_SURFACE_SCRIPT)],
        input=source.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    raw = completed.stdout.decode("utf-8")
    parsed = loads_strict_json(raw)
    required_keys = ("declarations", "attributes", "publicSignatures", "twigRegistrations")
    if not isinstance(parsed, dict) or not all(
        isinstance(parsed.get(key), list) and all(isinstance(v, str) for v in parsed[key])
        for key in required_keys
    ):
        raise ValueError("tools/php-surface.php returned unexpected JSON shape")
    return parsed


def public_surface_reasons(entry: Mapping[str, Any]) -> list[str]:
    """Determine which public-surface reasons require README pairing for a single recipe code change.

    Returns an empty list only when the change is demonstrably internal-only; unclassified recipe
    file types and parser/extractor failures fail closed with an explicit surface reason.
    """
    path: str = entry["path"]
    status: str = entry.get("status", "M")
    before: str | None = entry.get("before", None)
    after: str | None = entry.get("after", None)
    slash = path.find("/")
    inside = path[slash + 1 :] if slash >= 0 else path

    if inside == "manifest.json":
        return ["manifest.json"]
    if status == "A":
        return ["file added"]
    if status == "D":
        return ["file deleted"]
    if status.startswith("R"):
        return ["file renamed"]
    if status not in ("M", ""):
        return [f"file {status}"]
    if before is None and after is None:
        return ["changed"]

    prev = before if before is not None else ""
    nxt = after if after is not None else ""
    reasons: list[str] = []

    if inside.startswith("templates/") and inside.endswith(".twig"):
        try:
            a = extract_twig_surface(prev)
            b = extract_twig_surface(nxt)
        except Exception:
            return ["unparseable Twig template"]
        if a["props"] != b["props"]:
            reasons.append("props")
        if a["blocks"] != b["blocks"]:
            reasons.append("blocks")
        if a["controllers"] != b["controllers"]:
            reasons.append("data-controller")
        if a["actions"] != b["actions"]:
            reasons.append("data-action")
        if a["uxor_attrs"] != b["uxor_attrs"]:
            reasons.append("data-uxor-* attributes")
        if a["safe_filters"] != b["safe_filters"]:
            reasons.append("uxor_safe_* contract")
        if a["forms"] != b["forms"]:
            reasons.append("form contract")
        if a["csrf"] != b["csrf"]:
            reasons.append("CSRF guard")
        return reasons

    if inside.startswith("assets/controllers/") and inside.endswith(".js"):
        try:
            a = extract_controller_surface(prev)
            b = extract_controller_surface(nxt)
        except Exception:
            return ["unparseable JS controller"]
        if a["values"] != b["values"]:
            reasons.append("static values")
        if a["targets"] != b["targets"]:
            reasons.append("static targets")
        if a["outlets"] != b["outlets"]:
            reasons.append("static outlets")
        if a["classes"] != b["classes"]:
            reasons.append("static classes")
        if a["events"] != b["events"]:
            reasons.append("custom events")
        if a["actions"] != b["actions"]:
            reasons.append("controller actions")
        return reasons

    if inside.startswith("assets/lib/") and inside.endswith(".js"):
        try:
            a = extract_module_exports_surface(prev)
            b = extract_module_exports_surface(nxt)
        except Exception:
            return ["unparseable JS module"]
        if a["exports"] != b["exports"]:
            reasons.append("module exports")
        return reasons

    if inside.startswith("src/") and inside.endswith(".php"):
        try:
            a = extract_php_surface(prev)
            b = extract_php_surface(nxt)
        except Exception:
            return ["PHP surface extraction failed"]
        if a["declarations"] != b["declarations"] or a["publicSignatures"] != b["publicSignatures"]:
            reasons.append("public PHP signature")
        if a["attributes"] != b["attributes"]:
            reasons.append("PHP attributes")
        if a["twigRegistrations"] != b["twigRegistrations"]:
            reasons.append("Twig registration")
        return reasons

    if inside.startswith("assets/styles/") and inside.endswith(".css"):
        return []

    return ["unclassified recipe file"]


def pairing(
    entries: Sequence[str | Mapping[str, Any]],
    recipes: set[str] | frozenset[str],
    commits: Sequence[Mapping[str, str]],
) -> dict[str, Any]:
    """Compute README pairing results over changed paths or rich change descriptors."""
    normalized: list[dict[str, Any]] = [
        {"path": entry, "legacy": True} if isinstance(entry, str) else dict(entry)
        for entry in entries
    ]
    readme_changed = {
        entry["path"].split("/", 1)[0]
        for entry in normalized
        if _RECIPE_README_RE.match(entry["path"]) is not None
    }

    changed: dict[str, list[str]] = {}
    reasons_by_recipe: dict[str, set[str]] = {}
    touched_recipes: set[str] = set()

    for entry in normalized:
        recipe = recipe_code(entry["path"], recipes)
        if recipe is None:
            continue
        touched_recipes.add(recipe)
        if entry.get("legacy"):
            changed.setdefault(recipe, []).append(entry["path"])
            continue
        reasons = public_surface_reasons(entry)
        if not reasons:
            continue
        changed.setdefault(recipe, []).append(entry["path"])
        reasons_by_recipe.setdefault(recipe, set()).update(reasons)

    skipped_internal = sorted(r for r in touched_recipes if r not in changed)
    parsed_waivers = parse_waivers(commits, recipes)
    waivers: list[dict[str, str]] = parsed_waivers["waivers"]
    problems: list[str] = parsed_waivers["problems"]
    paired: list[str] = []
    waived: list[dict[str, str]] = []
    waived_ids: set[int] = set()

    for recipe in sorted(changed.keys()):
        code = changed[recipe]
        if recipe in readme_changed:
            paired.append(recipe)
            continue
        own = [waiver for waiver in waivers if waiver["recipe"] == recipe]
        if own:
            waived.extend(own)
            waived_ids.update(id(w) for w in own)
            continue
        file_list = f"{', '.join(code[:3])} and {len(code) - 3} more" if len(code) > 3 else ", ".join(code)
        recipe_reasons = reasons_by_recipe.get(recipe)
        detail = f" ({', '.join(sorted(recipe_reasons))})" if recipe_reasons else ""
        problems.append(f"{recipe}: {file_list} changed{detail}, {recipe}/README.md did not.")

    unused = [waiver for waiver in waivers if id(waiver) not in waived_ids]
    return {
        "changed": changed,
        "reasons": {k: sorted(v) for k, v in reasons_by_recipe.items()},
        "skipped_internal": skipped_internal,
        "paired": paired,
        "waived": waived,
        "unused": unused,
        "problems": problems,
    }


def parse_git_name_status_z(raw: str) -> list[dict[str, str]]:
    """Parse ``git diff --name-status --no-renames -z <base> HEAD`` output into ``{"status", "path"}`` records."""
    tokens = raw.split("\0")
    records: list[dict[str, str]] = []
    i = 0
    length = len(tokens)
    while i < length:
        status = tokens[i]
        i += 1
        if not status:
            continue
        if status.startswith(("R", "C")):
            old_path = tokens[i] if i < length else ""
            i += 1
            new_path = tokens[i] if i < length else ""
            i += 1
            if old_path:
                records.append({"status": status, "path": old_path})
            if new_path:
                records.append({"status": status, "path": new_path})
        else:
            path = tokens[i] if i < length else ""
            i += 1
            if path:
                records.append({"status": status, "path": path})
    return records


def summary(base: str, result: Mapping[str, Any]) -> str:
    """The Markdown for ``$GITHUB_STEP_SUMMARY``."""
    lines = [f"### README pairing since `{base[:7]}`", ""]
    lines.append(
        f"{len(result['changed'])} recipe(s) with public-surface changes: "
        f"{len(result['paired'])} with their README, {len(result['waived'])} waiver(s) accepted."
    )
    if result["skipped_internal"]:
        skipped_fmt = ", ".join(f"`{r}`" for r in result["skipped_internal"])
        lines.append(f"Internal-only changes skipped (no waiver needed): {skipped_fmt}.")
    if result["waived"]:
        lines.extend(["", "| Recipe | Commit | Reason |", "|---|---|---|"])
        for item in result["waived"]:
            escaped_reason = item["reason"].replace("|", "\\|")
            lines.append(f"| `{item['recipe']}` | {item['sha'][:7]} | {escaped_reason} |")
    if result["problems"]:
        lines.append("")
        lines.extend(f"- {problem}" for problem in result["problems"])
    return "\n".join(lines) + "\n"


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
    )
    return completed.stdout.decode("utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--base" in args:
        idx = args.index("--base")
        base = args[idx + 1] if idx + 1 < len(args) else ""
    else:
        branch = ""
        try:
            branch = _git("symbolic-ref", "-q", "HEAD").strip()
        except subprocess.CalledProcessError:
            pass
        base = ""
        if branch not in ("refs/heads/main", "refs/heads/dev"):
            try:
                base = _git("merge-base", "HEAD", "origin/dev").strip()
            except subprocess.CalledProcessError:
                pass

    if base == "":
        print("README pairing: no base (a push to main or dev, a run by hand, or no history shared with origin/dev): nothing to compare.")
        return 0

    try:
        base = _git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").strip()
    except subprocess.CalledProcessError:
        print(f'README pairing: the base "{base}" is not a commit here (a shallow clone? fetch the history).', file=sys.stderr)
        return 1

    def _recipes_at(rev: str) -> list[str]:
        found: list[str] = []
        for path in _git("ls-tree", "-r", "--name-only", rev).split("\n"):
            match = _RECIPE_MANIFEST_RE.match(path)
            if match is not None:
                found.append(match.group(1))
        return found

    recipes = set(_recipes_at(base)) | set(_recipes_at("HEAD"))

    def _read_blob(rev: str, path: str) -> str:
        try:
            return _git("show", f"{rev}:{path}")
        except subprocess.CalledProcessError:
            return ""

    raw_status = _git("diff", "--name-status", "--no-renames", "-z", base, "HEAD")
    diff_records = parse_git_name_status_z(raw_status)
    entries: list[dict[str, Any]] = []
    for record in diff_records:
        status = record["status"]
        path = record["path"]
        recipe = recipe_code(path, recipes)
        if recipe is None or status != "M" or path == f"{recipe}/manifest.json":
            entries.append({"status": status, "path": path})
        else:
            entries.append(
                {
                    "status": status,
                    "path": path,
                    "before": _read_blob(base, path),
                    "after": _read_blob("HEAD", path),
                }
            )

    raw_log = _git("log", "--format=%H%x00%B%x1e", f"{base}..HEAD")
    commits: list[dict[str, str]] = []
    for record in raw_log.split("\x1e"):
        cleaned = record[1:] if record.startswith("\n") else record
        if not cleaned:
            continue
        parts = cleaned.split("\x00", 1)
        commits.append({"sha": parts[0], "message": parts[1] if len(parts) > 1 else ""})

    result = pairing(entries, recipes, commits)
    internal_note = (
        f", {len(result['skipped_internal'])} internal-only skipped"
        if result["skipped_internal"]
        else ""
    )
    print(
        f"README pairing since {base[:7]} ({len(commits)} commit(s)): "
        f"{len(result['changed'])} recipe(s) with public-surface changes, "
        f"{len(result['paired'])} with their README, {len(result['waived'])} waiver(s) accepted{internal_note}."
    )
    for item in result["waived"]:
        print(f"Waived: {item['recipe']} ({item['sha'][:7]}): {item['reason']}")
    for item in result["unused"]:
        print(
            f"Not needed: the waiver for {item['recipe']} in {item['sha'][:7]} "
            "(its README changed, or its public surface did not)."
        )
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8", newline="") as fh:
            fh.write(summary(base, result))
    if result["problems"]:
        print("\n".join(result["problems"]), file=sys.stderr)
        print(_HOW, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
