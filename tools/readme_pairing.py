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

_JS_PRIVATE_RE = re.compile(r"#[A-Za-z_$][\w$]*", re.ASCII)
_JS_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*", re.ASCII)
_JS_NUMBER_RE = re.compile(
    r"(?:0[xX][\da-fA-F_]+n?|0[bB][01_]+n?|0[oO][0-7_]+n?|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?[\d_]+)?n?)",
    re.ASCII,
)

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

REGEX_PREFIX_KEYWORDS: frozenset[str] = frozenset(
    {
        "return",
        "case",
        "throw",
        "in",
        "instanceof",
        "typeof",
        "void",
        "delete",
        "new",
        "yield",
        "await",
        "of",
        "else",
        "do",
    }
)

MULTI_CHAR_PUNCTS: tuple[str, ...] = (
    ">>>=",
    "===",
    "!==",
    ">>>",
    "<<=",
    ">>=",
    "**=",
    "&&=",
    "||=",
    "??=",
    "...",
    "=>",
    "?.",
    "??",
    "&&",
    "||",
    "<=",
    ">=",
    "==",
    "!=",
    "++",
    "--",
    "**",
    "<<",
    ">>",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "&=",
    "|=",
    "^=",
)

JS_CONTINUATION_PREV: frozenset[str] = frozenset(
    {
        "=",
        "+",
        "-",
        "*",
        "/",
        "%",
        "**",
        "&&",
        "||",
        "??",
        "?",
        ":",
        ",",
        ".",
        "?.",
        "=>",
        "!",
        "~",
        "&",
        "|",
        "^",
        "<<",
        ">>",
        ">>>",
        "==",
        "!=",
        "===",
        "!==",
        "<",
        ">",
        "<=",
        ">=",
        "+=",
        "-=",
        "*=",
        "/=",
        "%=",
        "**=",
        "&&=",
        "||=",
        "??=",
        "&=",
        "|=",
        "^=",
        "<<=",
        ">>=",
        ">>>=",
        "typeof",
        "void",
        "delete",
        "new",
        "await",
        "in",
        "instanceof",
    }
)

JS_CONTINUATION_NEXT: frozenset[str] = frozenset(
    {
        ".",
        "?.",
        "?",
        ":",
        ",",
        "&&",
        "||",
        "??",
        "=>",
        "===",
        "!==",
        "==",
        "!=",
        "<=",
        ">=",
        "<",
        ">",
        "in",
        "instanceof",
    }
)

_JS_NO_SPACE_BEFORE_CURR: frozenset[str] = frozenset({")", "]", ",", ";", ":", ".", "?.", "++", "--"})
_JS_NO_SPACE_AFTER_PREV: frozenset[str] = frozenset({"(", "[", ".", "?.", "...", "!", "~"})
_JS_SPACE_BEFORE_PAREN_KEYWORDS: frozenset[str] = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "typeof",
        "void",
        "delete",
        "new",
        "await",
        "yield",
        "in",
        "of",
        "case",
    }
)
_JS_LITERAL_IDENTS: frozenset[str] = frozenset({"true", "false", "null", "undefined"})


def _normalize_space(text: str) -> str:
    return _WHITESPACE_RUN_RE.sub(" ", text).strip()


def _strip_edge_dashes(text: str) -> str:
    return _EDGE_DASH_RE.sub("", text).strip()


def _tok_at(tokens: Sequence[dict[str, Any]], index: int) -> dict[str, Any] | None:
    if 0 <= index < len(tokens):
        return tokens[index]
    return None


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


# --- JavaScript tokenizer and class/export surface extraction ---


def _tokenize_js(source: str) -> tuple[list[dict[str, Any]], dict[int, int]]:
    tokens: list[dict[str, Any]] = []
    pairs: dict[int, int] = {}
    delim_stack: list[tuple[str, int]] = []
    template_brace_depths: list[int] = []
    brace_depth = 0
    i = 0
    line = 1
    length = len(source)

    if source.startswith("#!"):
        while i < length and source[i] != "\n":
            i += 1

    def _scan_template_part(start_quote_index: int, is_head: bool) -> int:
        nonlocal line, brace_depth
        start_line = line
        idx = start_quote_index + 1
        while idx < length:
            ch = source[idx]
            if ch == "\\":
                if idx + 1 < length and source[idx + 1] == "\n":
                    line += 1
                idx += 2
                continue
            if ch == "`":
                value = source[start_quote_index : idx + 1]
                tokens.append({"type": "template" if is_head else "template_tail", "value": value, "line": start_line})
                return idx + 1
            if ch == "$" and idx + 1 < length and source[idx + 1] == "{":
                value = source[start_quote_index : idx + 2]
                tokens.append(
                    {"type": "template_head" if is_head else "template_middle", "value": value, "line": start_line}
                )
                template_brace_depths.append(brace_depth)
                brace_depth += 1
                return idx + 2
            if ch == "\n":
                line += 1
            idx += 1
        raise SyntaxError("Unterminated template literal")

    def _can_start_regex(prev: dict[str, Any] | None) -> bool:
        if prev is None:
            return True
        if prev["type"] in ("template_head", "template_middle"):
            return True
        if prev["type"] == "ident":
            return prev["value"] in REGEX_PREFIX_KEYWORDS
        if prev["type"] == "punct":
            return prev["value"] not in (")", "]", "++", "--")
        return False

    while i < length:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < length else ""

        if ch.isspace():
            if ch == "\n":
                line += 1
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < length and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            closed = False
            while i < length:
                if source[i] == "*" and i + 1 < length and source[i + 1] == "/":
                    i += 2
                    closed = True
                    break
                if source[i] == "\n":
                    line += 1
                i += 1
            if not closed:
                raise SyntaxError("Unterminated block comment")
            continue
        if ch in ("'", '"'):
            start = i
            start_line = line
            quote = ch
            i += 1
            closed = False
            while i < length:
                c = source[i]
                if c == "\\":
                    if i + 1 < length and source[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    raise SyntaxError("Unterminated string literal")
                i += 1
                if c == quote:
                    closed = True
                    break
            if not closed:
                raise SyntaxError("Unterminated string literal")
            tokens.append({"type": "string", "value": source[start:i], "line": start_line})
            continue
        if ch == "`":
            i = _scan_template_part(i, True)
            continue
        if ch == "/" and _can_start_regex(tokens[-1] if tokens else None):
            start = i
            start_line = line
            i += 1
            in_class = False
            closed = False
            while i < length:
                c = source[i]
                if c == "\\":
                    if i + 1 >= length or source[i + 1] == "\n":
                        raise SyntaxError("Unterminated regex literal")
                    i += 2
                    continue
                if c == "\n":
                    raise SyntaxError("Unterminated regex literal")
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise SyntaxError("Unterminated regex literal")
            while i < length and source[i].isascii() and source[i].isalpha():
                i += 1
            tokens.append({"type": "regex", "value": source[start:i], "line": start_line})
            continue
        if ch == "}" and template_brace_depths and brace_depth - 1 == template_brace_depths[-1]:
            template_brace_depths.pop()
            brace_depth -= 1
            i = _scan_template_part(i, False)
            continue
        if ch == "#" and nxt and (nxt.isascii() and (nxt.isalpha() or nxt in ("_", "$"))):
            m = _JS_PRIVATE_RE.match(source, i)
            assert m is not None
            tokens.append({"type": "private", "value": m.group(0), "line": line})
            i = m.end()
            continue
        if ch.isascii() and (ch.isalpha() or ch in ("_", "$")):
            m = _JS_IDENT_RE.match(source, i)
            assert m is not None
            tokens.append({"type": "ident", "value": m.group(0), "line": line})
            i = m.end()
            continue
        if (ch.isascii() and ch.isdigit()) or (ch == "." and nxt.isascii() and nxt.isdigit()):
            m = _JS_NUMBER_RE.match(source, i)
            assert m is not None
            tokens.append({"type": "number", "value": m.group(0), "line": line})
            i = m.end()
            continue

        matched: str | None = None
        for op in MULTI_CHAR_PUNCTS:
            if source.startswith(op, i):
                matched = op
                break
        value = matched if matched is not None else ch
        tok_idx = len(tokens)
        tokens.append({"type": "punct", "value": value, "line": line})
        i += len(value)

        if value in ("(", "[", "{"):
            if value == "{":
                brace_depth += 1
            delim_stack.append((value, tok_idx))
        elif value in (")", "]", "}"):
            expected = "(" if value == ")" else ("[" if value == "]" else "{")
            if not delim_stack or delim_stack[-1][0] != expected:
                raise SyntaxError(f"Unbalanced delimiter '{value}'")
            _, open_idx = delim_stack.pop()
            if value == "}":
                brace_depth -= 1
            pairs[open_idx] = tok_idx

    if template_brace_depths:
        raise SyntaxError("Unclosed template interpolation")
    if delim_stack:
        raise SyntaxError(f"Unclosed delimiter '{delim_stack[-1][0]}'")

    return tokens, pairs


def _js_needs_space(prev: Mapping[str, Any], curr: Mapping[str, Any]) -> bool:
    p = prev["value"]
    c = curr["value"]
    if prev["type"] in ("template_head", "template_middle") or curr["type"] in ("template_middle", "template_tail"):
        return False
    if curr["type"] == "punct" and c in _JS_NO_SPACE_BEFORE_CURR:
        return False
    if prev["type"] == "punct" and p in _JS_NO_SPACE_AFTER_PREV:
        return False
    if curr["type"] == "punct" and c == "(":
        if prev["type"] == "ident" and p not in _JS_SPACE_BEFORE_PAREN_KEYWORDS:
            return False
        if prev["type"] == "private" or (prev["type"] == "punct" and p in (")", "]", "*")):
            return False
    if curr["type"] == "punct" and c == "[" and (
        prev["type"] in ("ident", "private") or (prev["type"] == "punct" and p in (")", "]"))
    ):
        return False
    if prev["type"] == "punct" and p == "*" and (
        curr["type"] in ("ident", "private") or (curr["type"] == "punct" and c == "[")
    ):
        return False
    return True


def _format_js_tokens(token_slice: Sequence[dict[str, Any]]) -> str:
    filtered: list[dict[str, Any]] = []
    length = len(token_slice)
    for i, tok in enumerate(token_slice):
        nxt = token_slice[i + 1] if i + 1 < length else None
        if (
            tok["type"] == "punct"
            and tok["value"] == ","
            and nxt is not None
            and nxt["type"] == "punct"
            and nxt["value"] in (")", "]", "}")
        ):
            continue
        filtered.append(tok)

    parts: list[str] = []
    prev: dict[str, Any] | None = None
    for curr in filtered:
        if prev is not None and _js_needs_space(prev, curr):
            parts.append(" ")
        parts.append(curr["value"])
        prev = curr
    return "".join(parts)


def _summarize_js_initializer(
    init_tokens: Sequence[dict[str, Any]],
    pairs_offset: int,
    pairs: Mapping[int, int],
    include_literals_and_collections: bool = False,
) -> str:
    if not init_tokens:
        return ""
    if len(init_tokens) == 1:
        t = init_tokens[0]
        if (
            t["type"] in ("string", "number", "template")
            or (t["type"] == "ident" and t["value"] in _JS_LITERAL_IDENTS)
        ):
            return f" = {t['value']}"

    idx = 0
    tok0 = _tok_at(init_tokens, idx)
    is_async = tok0 is not None and tok0["type"] == "ident" and tok0["value"] == "async"
    if is_async:
        idx += 1

    tok = _tok_at(init_tokens, idx)
    nxt = _tok_at(init_tokens, idx + 1)
    if tok is not None and tok["type"] == "punct" and tok["value"] == "(":
        close_paren_global = pairs.get(pairs_offset + idx)
        if close_paren_global is not None:
            close_paren_local = close_paren_global - pairs_offset
            arrow = _tok_at(init_tokens, close_paren_local + 1)
            if arrow is not None and arrow["type"] == "punct" and arrow["value"] == "=>":
                params = _format_js_tokens(init_tokens[idx : close_paren_local + 1])
                return f" = {'async ' if is_async else ''}{params} =>"
    elif tok is not None and tok["type"] == "ident" and nxt is not None and nxt["type"] == "punct" and nxt["value"] == "=>":
        return f" = {'async ' if is_async else ''}({tok['value']}) =>"

    if tok is not None and tok["type"] == "ident" and tok["value"] == "function":
        cur = idx + 1
        gen = False
        cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok["type"] == "punct" and cur_tok["value"] == "*":
            gen = True
            cur += 1
            cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok["type"] == "ident":
            cur += 1
            cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok["type"] == "punct" and cur_tok["value"] == "(":
            close_paren_global = pairs.get(pairs_offset + cur)
            if close_paren_global is not None:
                close_paren_local = close_paren_global - pairs_offset
                params = _format_js_tokens(init_tokens[cur : close_paren_local + 1])
                return f" = {'async ' if is_async else ''}function{'*' if gen else ''}{params}"

    if include_literals_and_collections:
        first = init_tokens[0]
        if first["type"] == "punct" and first["value"] in ("{", "["):
            close_global = pairs.get(pairs_offset)
            if close_global == pairs_offset + len(init_tokens) - 1:
                return f" = {_format_js_tokens(init_tokens)}"
    return ""


def _consume_js_statement_expr(tokens: Sequence[dict[str, Any]], pairs: Mapping[int, int], start: int, limit: int) -> int:
    i = start
    while i < limit:
        tok = tokens[i]
        if tok["type"] == "punct" and tok["value"] == ";":
            break
        if i > start and tok["line"] > tokens[i - 1]["line"]:
            prev = tokens[i - 1]
            prev_continues = prev["type"] in ("punct", "ident") and prev["value"] in JS_CONTINUATION_PREV
            curr_continues = tok["type"] in ("punct", "ident") and tok["value"] in JS_CONTINUATION_NEXT
            if not prev_continues and not curr_continues:
                break
        if tok["type"] == "punct" and tok["value"] in ("(", "[", "{"):
            close = pairs.get(i)
            if close is None or close >= limit:
                raise SyntaxError(f"Unbalanced '{tok['value']}' in JS statement")
            i = close + 1
            continue
        i += 1
    return i


def _extract_class_members(
    tokens: Sequence[dict[str, Any]],
    pairs: Mapping[int, int],
    open_brace_idx: int,
) -> tuple[dict[str, list[str]], list[str]]:
    close_brace_idx = pairs.get(open_brace_idx)
    if close_brace_idx is None:
        raise SyntaxError("Unclosed JS class body")

    stimulus_statics: dict[str, list[str]] = {"values": [], "targets": [], "outlets": [], "classes": []}
    members: list[str] = []
    i = open_brace_idx + 1

    def _is_modifier_followed_by_name(idx: int, allow_newline: bool = True) -> bool:
        nxt = _tok_at(tokens, idx + 1)
        if nxt is None or idx + 1 >= close_brace_idx:
            return False
        if not allow_newline and nxt["line"] != tokens[idx]["line"]:
            return False
        if nxt["type"] == "punct" and nxt["value"] in ("(", "=", ";", "}"):
            return False
        return True

    while i < close_brace_idx:
        if tokens[i]["type"] == "punct" and tokens[i]["value"] == ";":
            i += 1
            continue

        nxt_tok = _tok_at(tokens, i + 1)
        if (
            tokens[i]["type"] == "ident"
            and tokens[i]["value"] == "static"
            and nxt_tok is not None
            and nxt_tok["type"] == "punct"
            and nxt_tok["value"] == "{"
        ):
            end_block = pairs.get(i + 1)
            if end_block is None or end_block >= close_brace_idx:
                raise SyntaxError("Unclosed static initialization block")
            i = end_block + 1
            continue

        is_static = False
        is_async = False
        is_generator = False
        accessor = ""

        if tokens[i]["type"] == "ident" and tokens[i]["value"] == "static" and _is_modifier_followed_by_name(i, True):
            is_static = True
            i += 1
        tok = _tok_at(tokens, i)
        if tok is not None and tok["type"] == "ident" and tok["value"] == "async" and _is_modifier_followed_by_name(i, False):
            is_async = True
            i += 1
            tok = _tok_at(tokens, i)
        if tok is not None and tok["type"] == "punct" and tok["value"] == "*":
            is_generator = True
            i += 1
            tok = _tok_at(tokens, i)
        if (
            not is_async
            and not is_generator
            and tok is not None
            and tok["type"] == "ident"
            and tok["value"] in ("get", "set")
            and _is_modifier_followed_by_name(i, True)
        ):
            accessor = tok["value"]
            i += 1

        name_tok = _tok_at(tokens, i)
        if name_tok is None or i >= close_brace_idx:
            raise SyntaxError("Unexpected end of JS class member")
        is_private = False
        if name_tok["type"] == "private":
            name = name_tok["value"]
            is_private = True
            i += 1
        elif name_tok["type"] == "ident":
            name = name_tok["value"]
            is_private = name.startswith("_")
            i += 1
        elif name_tok["type"] in ("string", "number"):
            name = name_tok["value"]
            i += 1
        elif name_tok["type"] == "punct" and name_tok["value"] == "[":
            close_bracket = pairs.get(i)
            if close_bracket is None or close_bracket >= close_brace_idx:
                raise SyntaxError("Unclosed computed class member name")
            name = _format_js_tokens(tokens[i : close_bracket + 1])
            i = close_bracket + 1
        else:
            raise SyntaxError(f"Unexpected token '{name_tok['value']}' in JS class body")

        after_name = _tok_at(tokens, i)
        if after_name is not None and after_name["type"] == "punct" and after_name["value"] == "(":
            close_paren = pairs.get(i)
            if close_paren is None or close_paren >= close_brace_idx:
                raise SyntaxError("Unclosed method parameter list")
            body_open = close_paren + 1
            body_open_tok = _tok_at(tokens, body_open)
            if body_open_tok is None or body_open_tok["type"] != "punct" or body_open_tok["value"] != "{":
                raise SyntaxError(f"Expected '{{' after method signature '{name}'")
            body_close = pairs.get(body_open)
            if body_close is None or body_close >= close_brace_idx:
                raise SyntaxError(f"Unclosed method body for '{name}'")
            if not is_private:
                params = _format_js_tokens(tokens[i : close_paren + 1])
                prefix = " ".join(
                    part
                    for part in (
                        "static" if is_static else "",
                        "async" if is_async else "",
                        accessor,
                        f"{'*' if is_generator else ''}{name}",
                    )
                    if part
                )
                members.append(f"{prefix}{params}")
            i = body_close + 1
            continue

        if is_async or is_generator or accessor:
            raise SyntaxError(f"Invalid modifiers on class field '{name}'")

        init_start = i
        init_end = i
        if after_name is not None and after_name["type"] == "punct" and after_name["value"] == "=":
            i += 1
            init_start = i
            init_end = _consume_js_statement_expr(tokens, pairs, init_start, close_brace_idx)
            i = init_end
        elif (
            after_name is not None
            and not (after_name["type"] == "punct" and after_name["value"] == ";")
            and after_name["line"] == name_tok["line"]
            and i < close_brace_idx
        ):
            raise SyntaxError(f"Unexpected token '{after_name['value']}' after class field '{name}'")
        semi = _tok_at(tokens, i)
        if semi is not None and semi["type"] == "punct" and semi["value"] == ";":
            i += 1

        if not is_private:
            init_slice = tokens[init_start:init_end]
            if is_static and name in stimulus_statics:
                stimulus_statics[name].append(_format_js_tokens(init_slice))
            else:
                summary_str = _summarize_js_initializer(init_slice, init_start, pairs, is_static)
                members.append(f"{'static ' if is_static else ''}{name}{summary_str}")

    return stimulus_statics, members


def _read_class_declaration(tokens: Sequence[dict[str, Any]], pairs: Mapping[int, int], class_idx: int) -> dict[str, Any]:
    cur = class_idx + 1
    name: str | None = None
    tok = _tok_at(tokens, cur)
    if tok is not None and tok["type"] == "ident" and tok["value"] != "extends":
        name = tok["value"]
        cur += 1
    brace_idx = cur
    while brace_idx < len(tokens):
        b_tok = tokens[brace_idx]
        if b_tok["type"] == "punct" and b_tok["value"] == "{":
            break
        if b_tok["type"] == "punct" and b_tok["value"] in ("(", "["):
            close = pairs.get(brace_idx)
            if close is None:
                raise SyntaxError("Unbalanced class extends expression")
            brace_idx = close + 1
            continue
        brace_idx += 1
    if brace_idx >= len(tokens) or tokens[brace_idx]["value"] != "{":
        raise SyntaxError("Missing class body")
    close_brace_idx = pairs.get(brace_idx)
    if close_brace_idx is None:
        raise SyntaxError("Unclosed class body")
    header = _format_js_tokens(tokens[class_idx:brace_idx])
    return {"name": name, "header": header, "open_brace_idx": brace_idx, "close_brace_idx": close_brace_idx}


def _find_first_top_level_comma(tokens: Sequence[dict[str, Any]], pairs: Mapping[int, int], start: int, end: int) -> int:
    i = start
    while i < end:
        tok = tokens[i]
        if tok["type"] == "punct" and tok["value"] == ",":
            return i
        if tok["type"] == "punct" and tok["value"] in ("(", "[", "{"):
            i = pairs.get(i, i) + 1
            continue
        i += 1
    return end


def extract_controller_surface(source: str) -> dict[str, list[str]]:
    """Extract the public documented surface of a Stimulus controller (`assets/controllers/*.js`)."""
    if not source.strip():
        return {"values": [], "targets": [], "outlets": [], "classes": [], "events": [], "actions": []}
    tokens, pairs = _tokenize_js(source)
    statics: dict[str, list[str]] = {"values": [], "targets": [], "outlets": [], "classes": []}
    actions: list[str] = []
    top_level_classes: dict[str, dict[str, Any]] = {}
    exported_classes: list[dict[str, Any]] = []
    exported_names: list[str] = []
    exported_names_seen: set[str] = set()

    i = 0
    length = len(tokens)
    while i < length:
        tok = tokens[i]
        if tok["type"] == "ident" and tok["value"] == "export":
            cur = i + 1
            is_default = False
            cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "default":
                is_default = True
                cur += 1
                cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "class":
                cls = _read_class_declaration(tokens, pairs, cur)
                exported_classes.append(cls)
                i = cls["close_brace_idx"] + 1
                continue
            if (
                is_default
                and cur_tok is not None
                and cur_tok["type"] == "ident"
                and cur_tok["value"] not in ("function", "async")
            ):
                end = _consume_js_statement_expr(tokens, pairs, cur, length)
                if end == cur + 1 and cur_tok["value"] not in exported_names_seen:
                    exported_names_seen.add(cur_tok["value"])
                    exported_names.append(cur_tok["value"])
                end_tok = _tok_at(tokens, end)
                i = end + 1 if (end_tok is not None and end_tok["value"] == ";") else end
                continue
            if not is_default and cur_tok is not None and cur_tok["type"] == "punct" and cur_tok["value"] == "{":
                close = pairs[cur]
                next_after = _tok_at(tokens, close + 1)
                if not (next_after is not None and next_after["type"] == "ident" and next_after["value"] == "from"):
                    j = cur + 1
                    while j < close:
                        if tokens[j]["type"] == "ident":
                            if tokens[j]["value"] == "as":
                                j += 2
                                continue
                            if tokens[j]["value"] not in exported_names_seen:
                                exported_names_seen.add(tokens[j]["value"])
                                exported_names.append(tokens[j]["value"])
                        j += 1
                i = close + 1
                continue
        if tok["type"] == "ident" and tok["value"] == "class":
            cls = _read_class_declaration(tokens, pairs, i)
            if cls["name"] is not None:
                top_level_classes[cls["name"]] = cls
            i = cls["close_brace_idx"] + 1
            continue
        if tok["type"] == "punct" and tok["value"] in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        i += 1

    for name in exported_names:
        if name in top_level_classes:
            exported_classes.append(top_level_classes[name])
    classes_to_inspect = exported_classes if exported_classes else list(top_level_classes.values())
    for cls in classes_to_inspect:
        stimulus_statics, members = _extract_class_members(tokens, pairs, cls["open_brace_idx"])
        for key in statics:
            statics[key].extend(stimulus_statics[key])
        actions.extend(members)

    for key in statics:
        statics[key].sort()

    events: set[str] = set()
    for idx in range(length):
        t0 = tokens[idx]
        t1 = _tok_at(tokens, idx + 1)
        t2 = _tok_at(tokens, idx + 2)
        t3 = _tok_at(tokens, idx + 3)
        if (
            t0["type"] == "ident"
            and t0["value"] == "this"
            and t1 is not None
            and t1["type"] == "punct"
            and t1["value"] == "."
            and t2 is not None
            and t2["type"] == "ident"
            and t2["value"] == "dispatch"
            and t3 is not None
            and t3["type"] == "punct"
            and t3["value"] == "("
        ):
            close_paren = pairs[idx + 3]
            arg_end = _find_first_top_level_comma(tokens, pairs, idx + 4, close_paren)
            events.add(f"dispatch:{_format_js_tokens(tokens[idx + 4 : arg_end])}")
        if (
            t0["type"] == "ident"
            and t0["value"] == "new"
            and t1 is not None
            and t1["type"] == "ident"
            and t1["value"] == "CustomEvent"
            and t2 is not None
            and t2["type"] == "punct"
            and t2["value"] == "("
        ):
            close_paren = pairs[idx + 2]
            arg_end = _find_first_top_level_comma(tokens, pairs, idx + 3, close_paren)
            events.add(f"custom:{_format_js_tokens(tokens[idx + 3 : arg_end])}")

    return {
        "values": statics["values"],
        "targets": statics["targets"],
        "outlets": statics["outlets"],
        "classes": statics["classes"],
        "events": sorted(events),
        "actions": sorted(set(actions)),
    }


def extract_module_exports_surface(source: str) -> dict[str, list[str]]:
    """Extract the public exported declarations and exported class public members of a shared JS module (`assets/lib/*.js`)."""
    if not source.strip():
        return {"exports": []}
    tokens, pairs = _tokenize_js(source)
    length = len(tokens)
    exports_set: set[str] = set()
    local_classes: dict[str, dict[str, Any]] = {}
    local_functions: dict[str, str] = {}

    def _record_class_export(prefix: str, cls: Mapping[str, Any]) -> None:
        exports_set.add(f"{prefix}{cls['header']}")
        class_label = cls["name"] if cls["name"] is not None else "default"
        stimulus_statics, members = _extract_class_members(tokens, pairs, cls["open_brace_idx"])
        for key, vals in stimulus_statics.items():
            for val in vals:
                exports_set.add(f"{class_label}::static {key} = {val}")
        for sig in members:
            exports_set.add(f"{class_label}::{sig}")

    def _read_function_decl(start_idx: int) -> dict[str, Any] | None:
        cur = start_idx
        is_async = False
        cur_tok = _tok_at(tokens, cur)
        if cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "async":
            is_async = True
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        if cur_tok is None or cur_tok["type"] != "ident" or cur_tok["value"] != "function":
            return None
        cur += 1
        is_gen = False
        cur_tok = _tok_at(tokens, cur)
        if cur_tok is not None and cur_tok["type"] == "punct" and cur_tok["value"] == "*":
            is_gen = True
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        name: str | None = None
        if cur_tok is not None and cur_tok["type"] == "ident":
            name = cur_tok["value"]
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        if cur_tok is None or cur_tok["type"] != "punct" or cur_tok["value"] != "(":
            raise SyntaxError("Expected parameter list in function declaration")
        close_paren = pairs[cur]
        body_open = close_paren + 1
        body_open_tok = _tok_at(tokens, body_open)
        if body_open_tok is None or body_open_tok["type"] != "punct" or body_open_tok["value"] != "{":
            raise SyntaxError("Expected function body")
        body_close = pairs[body_open]
        params = _format_js_tokens(tokens[cur : close_paren + 1])
        sig = f"{'async ' if is_async else ''}function{'*' if is_gen else ''}{f' {name}' if name else ''}{params}"
        return {"name": name, "sig": sig, "end": body_close + 1}

    # First pass: record non-exported top-level classes/functions for indirect `export { Foo }` / `export default Foo`.
    i = 0
    while i < length:
        tok = tokens[i]
        if tok["type"] == "ident" and tok["value"] == "export":
            i += 1
            t = _tok_at(tokens, i)
            if t is not None and t["type"] == "ident" and t["value"] == "default":
                i += 1
                t = _tok_at(tokens, i)
            if t is not None and t["type"] == "ident" and t["value"] == "class":
                cls = _read_class_declaration(tokens, pairs, i)
                i = cls["close_brace_idx"] + 1
                continue
            fn = _read_function_decl(i)
            if fn is not None:
                i = fn["end"]
                continue
            continue
        if tok["type"] == "ident" and tok["value"] == "class":
            cls = _read_class_declaration(tokens, pairs, i)
            if cls["name"] is not None:
                local_classes[cls["name"]] = cls
            i = cls["close_brace_idx"] + 1
            continue
        nxt_tok = _tok_at(tokens, i + 1)
        if (tok["type"] == "ident" and tok["value"] == "function") or (
            tok["type"] == "ident"
            and tok["value"] == "async"
            and nxt_tok is not None
            and nxt_tok["type"] == "ident"
            and nxt_tok["value"] == "function"
        ):
            fn = _read_function_decl(i)
            if fn is not None:
                if fn["name"] is not None:
                    local_functions[fn["name"]] = fn["sig"]
                i = fn["end"]
                continue
        if tok["type"] == "punct" and tok["value"] in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        i += 1

    # Second pass: extract all top-level exports.
    i = 0
    while i < length:
        tok = tokens[i]
        if tok["type"] == "ident" and tok["value"] == "export":
            cur = i + 1
            is_default = False
            cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "default":
                is_default = True
                cur += 1
                cur_tok = _tok_at(tokens, cur)

            if cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "class":
                cls = _read_class_declaration(tokens, pairs, cur)
                _record_class_export("export default " if is_default else "export ", cls)
                i = cls["close_brace_idx"] + 1
                continue

            cur_next = _tok_at(tokens, cur + 1)
            if (cur_tok is not None and cur_tok["type"] == "ident" and cur_tok["value"] == "function") or (
                cur_tok is not None
                and cur_tok["type"] == "ident"
                and cur_tok["value"] == "async"
                and cur_next is not None
                and cur_next["type"] == "ident"
                and cur_next["value"] == "function"
            ):
                fn = _read_function_decl(cur)
                assert fn is not None
                exports_set.add(f"{'export default ' if is_default else 'export '}{fn['sig']}")
                i = fn["end"]
                continue

            if (
                not is_default
                and cur_tok is not None
                and cur_tok["type"] == "ident"
                and cur_tok["value"] in ("const", "let", "var")
            ):
                decl_kind = cur_tok["value"]
                cur += 1
                while cur < length:
                    name_start = cur
                    t_cur = _tok_at(tokens, cur)
                    if t_cur is not None and t_cur["type"] == "punct" and t_cur["value"] in ("{", "["):
                        cur = pairs.get(cur, cur) + 1
                    elif t_cur is not None and t_cur["type"] == "ident":
                        cur += 1
                    else:
                        bad_val = t_cur["value"] if t_cur is not None else "EOF"
                        raise SyntaxError(f"Unexpected token '{bad_val}' in export {decl_kind}")
                    binding = _format_js_tokens(tokens[name_start:cur])
                    summary_str = ""
                    eq_tok = _tok_at(tokens, cur)
                    if eq_tok is not None and eq_tok["type"] == "punct" and eq_tok["value"] == "=":
                        cur += 1
                        init_start = cur
                        init_end = init_start
                        while init_end < length:
                            t = tokens[init_end]
                            if t["type"] == "punct" and t["value"] in (",", ";"):
                                break
                            if init_end > init_start and t["line"] > tokens[init_end - 1]["line"]:
                                prev = tokens[init_end - 1]
                                prev_cont = prev["type"] in ("punct", "ident") and prev["value"] in JS_CONTINUATION_PREV
                                curr_cont = t["type"] in ("punct", "ident") and t["value"] in JS_CONTINUATION_NEXT
                                if not prev_cont and not curr_cont:
                                    break
                            if t["type"] == "punct" and t["value"] in ("(", "[", "{"):
                                init_end = pairs.get(init_end, init_end) + 1
                                continue
                            init_end += 1
                        summary_str = _summarize_js_initializer(tokens[init_start:init_end], init_start, pairs, False)
                        cur = init_end
                    exports_set.add(f"export {decl_kind} {binding}{summary_str}")
                    sep_tok = _tok_at(tokens, cur)
                    if sep_tok is not None and sep_tok["type"] == "punct" and sep_tok["value"] == ",":
                        cur += 1
                        continue
                    if sep_tok is not None and sep_tok["type"] == "punct" and sep_tok["value"] == ";":
                        cur += 1
                    break
                i = cur
                continue

            if not is_default and cur_tok is not None and cur_tok["type"] == "punct" and cur_tok["value"] in ("{", "*"):
                clause_start = cur
                is_brace_export = cur_tok["value"] == "{"
                close_brace = pairs[cur] if is_brace_export else -1
                end = _consume_js_statement_expr(tokens, pairs, cur, length)
                exports_set.add(f"export {_format_js_tokens(tokens[clause_start:end])}")
                after_brace = _tok_at(tokens, close_brace + 1) if is_brace_export else None
                if is_brace_export and not (
                    after_brace is not None and after_brace["type"] == "ident" and after_brace["value"] == "from"
                ):
                    j = clause_start + 1
                    while j < close_brace:
                        if tokens[j]["type"] == "ident":
                            if tokens[j]["value"] == "as":
                                j += 2
                                continue
                            local_name = tokens[j]["value"]
                            if local_name in local_classes:
                                _record_class_export("export ", local_classes[local_name])
                            elif local_name in local_functions:
                                exports_set.add(f"export {local_functions[local_name]}")
                        j += 1
                end_tok = _tok_at(tokens, end)
                i = end + 1 if (end_tok is not None and end_tok["value"] == ";") else end
                continue

            if is_default:
                expr_end = _consume_js_statement_expr(tokens, pairs, cur, length)
                expr_slice = tokens[cur:expr_end]
                if len(expr_slice) == 1 and expr_slice[0]["type"] == "ident":
                    local_name = expr_slice[0]["value"]
                    if local_name in local_classes:
                        _record_class_export("export default ", local_classes[local_name])
                    elif local_name in local_functions:
                        exports_set.add(f"export default {local_functions[local_name]}")
                    else:
                        exports_set.add(f"export default {local_name}")
                else:
                    summary_str = _summarize_js_initializer(expr_slice, cur, pairs, False)
                    exports_set.add(f"export default{summary_str or ' <expr>'}")
                end_tok = _tok_at(tokens, expr_end)
                i = expr_end + 1 if (end_tok is not None and end_tok["value"] == ";") else expr_end
                continue

        if tok["type"] == "punct" and tok["value"] in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        i += 1

    return {"exports": sorted(exports_set)}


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
