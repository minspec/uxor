"""Shared ES2022 JavaScript/TypeScript lexer and lightweight AST extractors.

Python 3.12+ standard library only (zero Node/npm, zero whole-file regex scraping).
All lexing fails closed on malformed tokens or unbalanced delimiters with ``JsSyntaxError``.

Consumers:
- ``tools/security_policy.py``: token/AST executable-sink scanning (``scan_js_sinks``)
- ``tools/recipe_imports.py``: ES module static/re-export/dynamic specifier extraction
  (``extract_module_specifiers``)
- ``tools/readme_pairing.py``: Stimulus controller and shared JS module public surface extraction
  (``extract_controller_surface``, ``extract_module_exports_surface``, ``extract_js_surface``)
- ``tools/js_duplication.py``: JS token stream and declaration/export name extraction
  (``tokenize_js``, ``extract_exported_declaration_names``, ``extract_declared_names``)
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
import unicodedata


class JsSyntaxError(SyntaxError):
    """Raised when JavaScript source is malformed (unterminated token or unbalanced delimiter)."""

    def __init__(self, reason: str, *, line: int = 1, col: int = 1) -> None:
        self.reason = reason
        self.line = line
        self.col = col
        super().__init__(f"{reason} (line {line}, col {col})")


@dataclass(frozen=True, slots=True)
class JsToken:
    """A single lexical token with exact 1-based start/end positions."""

    kind: str
    value: str
    line: int
    col: int
    end_line: int
    end_col: int


# Keywords after which `/` begins a RegExp literal rather than division.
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
        "export",
        "default",
        "extends",
    }
)

# Keywords whose `(...)` header closes a statement condition so a following `/` begins a RegExp literal.
_STATEMENT_HEADER_KEYWORDS: frozenset[str] = frozenset({"if", "while", "with", "for"})

# Multi-character ES2022 punctuators ordered longest-first.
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

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_OCT_DIGITS = frozenset("01234567")
_BIN_DIGITS = frozenset("01")
_DEC_DIGITS = frozenset("0123456789")

_SIMPLE_STRING_ESCAPES: dict[str, str] = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "0": "\0",
    "'": "'",
    '"': '"',
    "`": "`",
    "\\": "\\",
}

_IDENT_START_CATEGORIES = frozenset({"Lu", "Ll", "Lt", "Lm", "Lo", "Nl"})
_IDENT_CONT_CATEGORIES = frozenset({"Lu", "Ll", "Lt", "Lm", "Lo", "Nl", "Mn", "Mc", "Nd", "Pc"})

# Formatting and statement-continuation tables used by surface extractors.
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

# Security sink tables.
_DOM_HTML_WRITE_PROPS: frozenset[str] = frozenset({"innerHTML", "outerHTML", "srcdoc"})
_DOM_HTML_CALL_METHODS: frozenset[str] = frozenset(
    {"insertAdjacentHTML", "setHTMLUnsafe", "createContextualFragment"}
)
_DOC_WRITE_METHODS: frozenset[str] = frozenset({"write", "writeln"})
_GLOBAL_OBJECTS: frozenset[str] = frozenset({"window", "globalThis", "self", "top", "parent", "frames"})
_TIMER_FUNCTIONS: frozenset[str] = frozenset({"setTimeout", "setInterval"})
_ASSIGN_OPS: frozenset[str] = frozenset({"=", "+=", "||=", "&&=", "??="})
_NON_CALL_KEYWORDS: frozenset[str] = frozenset(
    {
        "if",
        "while",
        "for",
        "switch",
        "catch",
        "with",
        "return",
        "throw",
        "typeof",
        "void",
        "delete",
        "in",
        "of",
        "instanceof",
        "new",
        "case",
        "yield",
        "await",
        "export",
        "default",
        "else",
        "do",
        "class",
        "function",
        "const",
        "let",
        "var",
        "extends",
        "import",
    }
)
_OBJECT_LITERAL_PREV_PUNCTS: frozenset[str] = frozenset(
    {
        "(",
        "[",
        ",",
        ":",
        "=",
        "+=",
        "-=",
        "*=",
        "/=",
        "%=",
        "**=",
        "<<=",
        ">>=",
        ">>>=",
        "&=",
        "|=",
        "^=",
        "&&=",
        "||=",
        "??=",
        "?",
        "&&",
        "||",
        "??",
        "+",
        "-",
        "*",
        "/",
        "%",
        "**",
        "!",
        "~",
        "&",
        "|",
        "^",
        "<<",
        ">>",
        ">>>",
        "<",
        ">",
        "<=",
        ">=",
        "==",
        "!=",
        "===",
        "!==",
        "...",
    }
)
_OBJECT_LITERAL_PREV_KEYWORDS: frozenset[str] = frozenset(
    {
        "return",
        "throw",
        "yield",
        "await",
        "default",
        "typeof",
        "void",
        "delete",
        "in",
        "of",
        "instanceof",
        "new",
        "case",
        "extends",
    }
)
_CLASS_HERITAGE_STOP_KEYWORDS: frozenset[str] = frozenset(
    {
        "return",
        "throw",
        "const",
        "let",
        "var",
        "if",
        "else",
        "for",
        "while",
        "do",
        "switch",
        "case",
        "default",
        "try",
        "catch",
        "finally",
        "export",
        "import",
        "break",
        "continue",
        "function",
        "with",
        "debugger",
    }
)
_NON_GROUPING_PAREN_PREDECESSOR_KINDS: frozenset[str] = frozenset(
    {"private", "number", "string", "template", "template_tail", "regex"}
)
_MEMBER_RECEIVER_KINDS: frozenset[str] = frozenset(
    {"ident", "private", "number", "string", "template", "template_tail", "regex"}
)


def _is_ascii_ident_start(ch: str) -> bool:
    o = ord(ch)
    return (65 <= o <= 90) or (97 <= o <= 122) or o == 95 or o == 36


def _is_ascii_ident_cont(ch: str) -> bool:
    o = ord(ch)
    return (65 <= o <= 90) or (97 <= o <= 122) or (48 <= o <= 57) or o == 95 or o == 36


def _is_ident_start(ch: str) -> bool:
    if ch.isascii():
        return _is_ascii_ident_start(ch)
    return unicodedata.category(ch) in _IDENT_START_CATEGORIES


def _is_ident_cont(ch: str) -> bool:
    if ch.isascii():
        return _is_ascii_ident_cont(ch)
    if ch in ("\u200c", "\u200d"):
        return True
    return unicodedata.category(ch) in _IDENT_CONT_CATEGORIES


def _is_line_terminator(ch: str) -> bool:
    return ch in ("\n", "\r", "\u2028", "\u2029")


def _is_ws(ch: str) -> bool:
    return ch in (" ", "\t", "\v", "\f", "\xa0", "\ufeff") or (not ch.isascii() and ch.isspace())


def _consume_unicode_escape(source: str, backslash_idx: int, line: int, col: int) -> tuple[str, int]:
    """Read ``\\uXXXX`` or ``\\u{H...}`` starting at ``backslash_idx``; returns ``(decoded_char, next_idx)``."""
    length = len(source)
    if backslash_idx + 1 >= length or source[backslash_idx + 1] != "u":
        raise JsSyntaxError("Invalid escape in identifier", line=line, col=col)
    if backslash_idx + 2 < length and source[backslash_idx + 2] == "{":
        end = source.find("}", backslash_idx + 3)
        if end == -1 or end == backslash_idx + 3:
            raise JsSyntaxError("Invalid Unicode code point escape", line=line, col=col)
        hex_digits = source[backslash_idx + 3 : end]
        if not all(c in _HEX_DIGITS for c in hex_digits):
            raise JsSyntaxError("Invalid Unicode code point escape", line=line, col=col)
        code_point = int(hex_digits, 16)
        if code_point > 0x10FFFF:
            raise JsSyntaxError("Unicode code point escape out of range", line=line, col=col)
        return chr(code_point), end + 1
    if backslash_idx + 6 > length:
        raise JsSyntaxError("Invalid Unicode escape", line=line, col=col)
    hex_digits = source[backslash_idx + 2 : backslash_idx + 6]
    if not all(c in _HEX_DIGITS for c in hex_digits):
        raise JsSyntaxError("Invalid Unicode escape", line=line, col=col)
    return chr(int(hex_digits, 16)), backslash_idx + 6


def decode_js_ident(raw: str) -> str:
    """Decode any ES2022 ``\\uXXXX`` / ``\\u{...}`` escapes in a JS identifier."""
    if "\\" not in raw:
        return raw
    out: list[str] = []
    i = 0
    length = len(raw)
    while i < length:
        if raw[i] == "\\":
            ch, i = _consume_unicode_escape(raw, i, 1, 1)
            out.append(ch)
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def _decode_escaped_body(body: str, *, normalize_cr: bool = False) -> str:
    """Decode escape sequences in the inner text of a JS string or template literal."""
    if normalize_cr and "\r" in body:
        body = body.replace("\r\n", "\n").replace("\r", "\n")
    if "\\" not in body:
        return body
    out: list[str] = []
    i = 0
    length = len(body)
    while i < length:
        ch = body[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= length:
            break
        esc = body[i]
        if esc == "\r":
            i += 2 if (i + 1 < length and body[i + 1] == "\n") else 1
            continue
        if esc in ("\n", "\u2028", "\u2029"):
            i += 1
            continue
        if esc == "x" and i + 3 <= length and all(c in _HEX_DIGITS for c in body[i + 1 : i + 3]):
            out.append(chr(int(body[i + 1 : i + 3], 16)))
            i += 3
            continue
        if esc == "u":
            if i + 1 < length and body[i + 1] == "{":
                end = body.find("}", i + 2)
                if end != -1 and end > i + 2 and all(c in _HEX_DIGITS for c in body[i + 2 : end]):
                    cp = int(body[i + 2 : end], 16)
                    if cp <= 0x10FFFF:
                        out.append(chr(cp))
                        i = end + 1
                        continue
            elif i + 5 <= length and all(c in _HEX_DIGITS for c in body[i + 1 : i + 5]):
                out.append(chr(int(body[i + 1 : i + 5], 16)))
                i += 5
                continue
        if esc in _SIMPLE_STRING_ESCAPES:
            out.append(_SIMPLE_STRING_ESCAPES[esc])
            i += 1
            continue
        out.append(esc)
        i += 1
    return "".join(out)


def decode_js_string(raw: str) -> str:
    """Decode a JS single- or double-quoted string literal token into its string value."""
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return _decode_escaped_body(raw[1:-1], normalize_cr=False)
    return raw


def decode_js_template(raw: str) -> str:
    """Decode a no-substitution JS template literal token (`` `...` ``) into its string value."""
    if len(raw) >= 2 and raw[0] == "`" and raw[-1] == "`":
        return _decode_escaped_body(raw[1:-1], normalize_cr=True)
    return raw


def _lex_js_internal(
    source: str,
    *,
    include_comments: bool = False,
    check_balance: bool = True,
) -> tuple[list[JsToken], dict[int, int], set[int], set[int], list[int | None]]:
    """Lex ES2022 JS/TS source and return ``(tokens, pairs, class_body_braces, object_literal_braces, enclosing_brace)``."""
    tokens: list[JsToken] = []
    pairs: dict[int, int] = {}
    close_to_open: dict[int, int] = {}
    template_prev_open: dict[int, int] = {}
    # Stack entries: (open_delim, token_index, start_line, start_col)
    delim_stack: list[tuple[str, int, int, int]] = []
    # Active `{` token indices (or `None` sentinel for `${` template interpolation boundaries).
    brace_stack: list[int | None] = []
    enclosing_brace: list[int | None] = []
    # For each active template interpolation, records the brace_depth outside `${`.
    template_brace_depths: list[int] = []
    # Records token indices of `)` that close an if/while/with/for header (so `/` starts a regex).
    statement_header_close_parens: set[int] = set()
    # Exact brace classification shared between regex disambiguation and AST scanners.
    class_body_braces: set[int] = set()
    class_open_to_kw: dict[int, int] = {}
    func_open_to_start: dict[int, int] = {}
    object_literal_braces: set[int] = set()
    # Records token indices of `{` that open an expression (object/function/class expression), and their closing `}`.
    expr_open_braces: set[int] = set()
    expr_close_braces: set[int] = set()
    # Records token indices of `{` that open an arrow function body (`=> { ... }`), and their closing `}`.
    # Arrow bodies are statement blocks inside (never object literals), while same-line `/` after `}` is division.
    arrow_open_braces: set[int] = set()
    arrow_close_braces: set[int] = set()
    # Records token indices of postfix TypeScript `!` non-null assertions (so `/` is division, not regex).
    postfix_bangs: set[int] = set()

    brace_depth = 0
    prev_code_idx: int | None = None
    i = 0
    line = 1
    col = 1
    length = len(source)

    # Strip optional UTF-8 BOM.
    if source.startswith("\ufeff"):
        i = 1

    # Optional ES2023 hashbang (`#!...`) at start of file.
    if source.startswith("#!", i):
        start = i
        start_line, start_col = line, col
        while i < length and not _is_line_terminator(source[i]):
            i += 1
            col += 1
        if include_comments:
            tokens.append(JsToken("comment", source[start:i], start_line, start_col, line, col))
            enclosing_brace.append(None)

    def _advance_newline() -> None:
        nonlocal i, line, col
        if source[i] == "\r" and i + 1 < length and source[i + 1] == "\n":
            i += 2
        else:
            i += 1
        line += 1
        col = 1

    def _emit_code(kind: str, value: str, start_line: int, start_col: int) -> int:
        nonlocal prev_code_idx
        idx = len(tokens)
        tokens.append(JsToken(kind, value, start_line, start_col, line, col))
        enclosing_brace.append(brace_stack[-1] if brace_stack else None)
        prev_code_idx = idx
        return idx

    def _scan_template_part(
        start_idx: int,
        start_line: int,
        start_col: int,
        is_head: bool,
        prev_interp_idx: int | None = None,
    ) -> None:
        nonlocal i, line, col, brace_depth
        i = start_idx + 1
        col = start_col + 1
        while i < length:
            ch = source[i]
            if ch == "\\":
                if i + 1 >= length:
                    raise JsSyntaxError("Unterminated template literal", line=start_line, col=start_col)
                i += 1
                col += 1
                if _is_line_terminator(source[i]):
                    _advance_newline()
                else:
                    i += 1
                    col += 1
                continue
            if ch == "`":
                i += 1
                col += 1
                value = source[start_idx:i]
                tok_idx = _emit_code("template" if is_head else "template_tail", value, start_line, start_col)
                if prev_interp_idx is not None:
                    template_prev_open[tok_idx] = prev_interp_idx
                return
            if ch == "$" and i + 1 < length and source[i + 1] == "{":
                open_interp_line, open_interp_col = line, col
                i += 2
                col += 2
                value = source[start_idx:i]
                tok_idx = _emit_code(
                    "template_head" if is_head else "template_middle", value, start_line, start_col
                )
                if prev_interp_idx is not None:
                    template_prev_open[tok_idx] = prev_interp_idx
                template_brace_depths.append(brace_depth)
                delim_stack.append(("${", tok_idx, open_interp_line, open_interp_col))
                brace_stack.append(None)
                brace_depth += 1
                return
            if _is_line_terminator(ch):
                _advance_newline()
            else:
                i += 1
                col += 1
        raise JsSyntaxError("Unterminated template literal", line=start_line, col=start_col)

    def _prev_non_comment_before(tok_idx: int) -> tuple[int, JsToken] | None:
        j = tok_idx - 1
        while j >= 0:
            if tokens[j].kind != "comment":
                return j, tokens[j]
            j -= 1
        return None

    def _is_non_member_keyword(tok_idx: int, kw_name: str) -> bool:
        tok = tokens[tok_idx]
        if tok.kind != "ident" or decode_js_ident(tok.value) != kw_name:
            return False
        before = _prev_non_comment_before(tok_idx)
        return before is None or not (before[1].kind == "punct" and before[1].value in (".", "?."))

    def _can_start_regex(slash_line: int) -> bool:
        if prev_code_idx is None:
            return True
        prev = tokens[prev_code_idx]
        if prev.kind in ("template_head", "template_middle"):
            return True
        if prev.kind == "ident":
            before_kw = _prev_non_comment_before(prev_code_idx)
            if before_kw is not None and before_kw[1].kind == "punct" and before_kw[1].value in (".", "?."):
                return False
            return decode_js_ident(prev.value) in REGEX_PREFIX_KEYWORDS
        if prev.kind == "punct":
            if prev.value == ")":
                return prev_code_idx in statement_header_close_parens
            if prev.value == "}":
                if prev_code_idx in expr_close_braces:
                    return False
                if prev_code_idx in arrow_close_braces:
                    return prev.end_line < slash_line
                return True
            if prev.value == "!":
                return prev_code_idx not in postfix_bangs
            return prev.value not in ("]", "++", "--")
        return False

    def _is_ternary_colon(colon_idx: int) -> bool:
        if delim_stack:
            top_delim, top_idx, _, _ = delim_stack[-1]
            if top_delim in ("(", "[", "${") or (top_delim == "{" and top_idx in object_literal_braces):
                return True
        cur = colon_idx - 1
        nested_colons = 0
        while cur >= 0:
            t = tokens[cur]
            if t.kind == "comment":
                cur -= 1
                continue
            if t.kind == "punct":
                if t.value in (")", "]", "}"):
                    open_idx = close_to_open.get(cur)
                    if open_idx is None:
                        return False
                    cur = open_idx - 1
                    continue
                if t.value in ("(", "[", "{", ";"):
                    return False
                if t.value == ":":
                    nested_colons += 1
                elif t.value == "?":
                    if nested_colons == 0:
                        return True
                    nested_colons -= 1
            elif t.kind in ("template_tail", "template_middle"):
                open_tpl = template_prev_open.get(cur)
                if open_tpl is None:
                    return False
                cur = open_tpl if tokens[open_tpl].kind == "template_middle" else open_tpl - 1
                continue
            elif t.kind == "template_head":
                return False
            elif t.kind == "ident":
                kw = decode_js_ident(t.value)
                if kw in ("case", "default"):
                    before_kw = _prev_non_comment_before(cur)
                    if before_kw is None or not (before_kw[1].kind == "punct" and before_kw[1].value in (".", "?.")):
                        return False
            cur -= 1
        return False

    def _is_expression_position_after(
        prev_idx: int | None,
        *,
        allow_arrow: bool,
        allow_export_default: bool,
    ) -> bool:
        if prev_idx is None:
            return False
        prev = tokens[prev_idx]
        if prev.kind in ("template_head", "template_middle"):
            return True
        if prev.kind == "ident":
            before_kw = _prev_non_comment_before(prev_idx)
            if before_kw is not None and before_kw[1].kind == "punct" and before_kw[1].value in (".", "?."):
                return False
            kw = decode_js_ident(prev.value)
            if kw == "default":
                return (
                    allow_export_default
                    and before_kw is not None
                    and before_kw[1].kind == "ident"
                    and decode_js_ident(before_kw[1].value) == "export"
                )
            return kw in _OBJECT_LITERAL_PREV_KEYWORDS
        if prev.kind == "punct":
            if prev.value == "=>":
                return allow_arrow
            if prev.value == "!":
                return prev_idx not in postfix_bangs
            if prev.value == ":":
                return _is_ternary_colon(prev_idx)
            if prev.value == ",":
                if delim_stack and delim_stack[-1][0] == "{" and delim_stack[-1][1] in object_literal_braces:
                    return False
                return True
            return prev.value in _OBJECT_LITERAL_PREV_PUNCTS
        return False

    def _find_class_header_before_brace() -> int | None:
        if prev_code_idx is None:
            return None
        # Form 1: `class {`
        if _is_non_member_keyword(prev_code_idx, "class"):
            return prev_code_idx
        # Form 2: `class Name {`
        prev = tokens[prev_code_idx]
        if prev.kind == "ident" and decode_js_ident(prev.value) != "extends":
            before_name = _prev_non_comment_before(prev_code_idx)
            if before_name is not None and _is_non_member_keyword(before_name[0], "class"):
                return before_name[0]
        # Form 3: `class [Name] extends <LeftHandSideExpression> {`
        cur = prev_code_idx
        while cur >= 0:
            t = tokens[cur]
            if t.kind == "comment":
                cur -= 1
                continue
            if t.kind == "ident" and decode_js_ident(t.value) == "extends":
                before_ext = _prev_non_comment_before(cur)
                if before_ext is None:
                    return None
                if before_ext[1].kind == "punct" and before_ext[1].value in (".", "?."):
                    cur -= 1
                    continue
                if _is_non_member_keyword(before_ext[0], "class"):
                    return before_ext[0]
                if before_ext[1].kind == "ident" and decode_js_ident(before_ext[1].value) != "extends":
                    before_name = _prev_non_comment_before(before_ext[0])
                    if before_name is not None and _is_non_member_keyword(before_name[0], "class"):
                        return before_name[0]
                return None
            if t.kind == "punct":
                if t.value in (")", "]", "}"):
                    open_idx = close_to_open.get(cur)
                    if open_idx is None:
                        return None
                    if t.value == "}":
                        if open_idx in class_open_to_kw:
                            cur = class_open_to_kw[open_idx] - 1
                            continue
                        if open_idx in func_open_to_start:
                            cur = func_open_to_start[open_idx] - 1
                            continue
                        if open_idx not in expr_open_braces:
                            return None
                    cur = open_idx - 1
                    continue
                if t.value in (".", "?.", "!"):
                    cur -= 1
                    continue
                return None
            if t.kind in ("template_tail", "template_middle"):
                open_tpl = template_prev_open.get(cur)
                if open_tpl is None:
                    return None
                cur = open_tpl if tokens[open_tpl].kind == "template_middle" else open_tpl - 1
                continue
            if t.kind in ("ident", "private", "string", "number", "template"):
                if t.kind == "ident" and decode_js_ident(t.value) in _CLASS_HERITAGE_STOP_KEYWORDS:
                    before_kw = _prev_non_comment_before(cur)
                    if before_kw is None or not (before_kw[1].kind == "punct" and before_kw[1].value in (".", "?.")):
                        return None
                cur -= 1
                continue
            return None
        return None

    def _find_function_header_before_brace(close_paren_idx: int) -> int | None:
        if close_paren_idx in statement_header_close_parens:
            return None
        open_paren = close_to_open.get(close_paren_idx)
        if open_paren is None:
            return None
        cur = _prev_non_comment_before(open_paren)
        if cur is None:
            return None
        # Optional function name (not `function` itself).
        if cur[1].kind == "ident" and decode_js_ident(cur[1].value) != "function":
            cur = _prev_non_comment_before(cur[0])
            if cur is None:
                return None
        # Optional generator `*`.
        if cur[1].kind == "punct" and cur[1].value == "*":
            cur = _prev_non_comment_before(cur[0])
            if cur is None:
                return None
        if cur[1].kind != "ident" or decode_js_ident(cur[1].value) != "function":
            return None
        fn_idx, fn_tok = cur
        before_fn = _prev_non_comment_before(fn_idx)
        if before_fn is not None and before_fn[1].kind == "punct" and before_fn[1].value in (".", "?."):
            return None
        if (
            before_fn is not None
            and before_fn[1].kind == "ident"
            and decode_js_ident(before_fn[1].value) == "async"
            and before_fn[1].end_line == fn_tok.line
        ):
            before_async = _prev_non_comment_before(before_fn[0])
            if before_async is None or not (
                before_async[1].kind == "punct" and before_async[1].value in (".", "?.")
            ):
                return before_fn[0]
        return fn_idx

    while i < length:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < length else ""

        # Line terminators and whitespace.
        if _is_line_terminator(ch):
            _advance_newline()
            continue
        if _is_ws(ch):
            i += 1
            col += 1
            continue

        start = i
        start_line = line
        start_col = col

        # Single-line comment `// ...`
        if ch == "/" and nxt == "/":
            i += 2
            col += 2
            while i < length and not _is_line_terminator(source[i]):
                i += 1
                col += 1
            if include_comments:
                tokens.append(JsToken("comment", source[start:i], start_line, start_col, line, col))
                enclosing_brace.append(brace_stack[-1] if brace_stack else None)
            continue

        # Block comment `/* ... */`
        if ch == "/" and nxt == "*":
            i += 2
            col += 2
            closed = False
            while i < length:
                if source[i] == "*" and i + 1 < length and source[i + 1] == "/":
                    i += 2
                    col += 2
                    closed = True
                    break
                if _is_line_terminator(source[i]):
                    _advance_newline()
                else:
                    i += 1
                    col += 1
            if not closed:
                raise JsSyntaxError("Unterminated block comment", line=start_line, col=start_col)
            if include_comments:
                tokens.append(JsToken("comment", source[start:i], start_line, start_col, line, col))
                enclosing_brace.append(brace_stack[-1] if brace_stack else None)
            continue

        # Single- and double-quoted string literals.
        if ch in ("'", '"'):
            quote = ch
            i += 1
            col += 1
            closed = False
            while i < length:
                c = source[i]
                if c == "\\":
                    if i + 1 >= length:
                        raise JsSyntaxError("Unterminated string literal", line=start_line, col=start_col)
                    i += 1
                    col += 1
                    if _is_line_terminator(source[i]):
                        _advance_newline()
                    else:
                        i += 1
                        col += 1
                    continue
                if c in ("\n", "\r"):
                    raise JsSyntaxError("Unterminated string literal", line=start_line, col=start_col)
                i += 1
                col += 1
                if c == quote:
                    closed = True
                    break
            if not closed:
                raise JsSyntaxError("Unterminated string literal", line=start_line, col=start_col)
            _emit_code("string", source[start:i], start_line, start_col)
            continue

        # Template literal start `` `... ``
        if ch == "`":
            _scan_template_part(start, start_line, start_col, True)
            continue

        # Closing brace of a template interpolation `${ ... }`
        if ch == "}" and template_brace_depths and brace_depth - 1 == template_brace_depths[-1]:
            open_interp_idx: int | None = None
            if check_balance:
                if not delim_stack or delim_stack[-1][0] != "${":
                    unclosed = delim_stack[-1] if delim_stack else ("?", -1, start_line, start_col)
                    raise JsSyntaxError(
                        f"Unclosed delimiter '{unclosed[0]}' inside template interpolation",
                        line=unclosed[2],
                        col=unclosed[3],
                    )
                _, open_interp_idx, _, _ = delim_stack.pop()
            elif delim_stack and delim_stack[-1][0] == "${":
                _, open_interp_idx, _, _ = delim_stack.pop()
            if brace_stack and brace_stack[-1] is None:
                brace_stack.pop()
            template_brace_depths.pop()
            brace_depth -= 1
            _scan_template_part(start, start_line, start_col, False, prev_interp_idx=open_interp_idx)
            continue

        # Regular expression literal vs division `/`.
        if ch == "/" and _can_start_regex(start_line):
            i += 1
            col += 1
            in_class = False
            closed = False
            while i < length:
                c = source[i]
                if c == "\\":
                    if i + 1 >= length or _is_line_terminator(source[i + 1]):
                        raise JsSyntaxError("Unterminated regex literal", line=start_line, col=start_col)
                    i += 2
                    col += 2
                    continue
                if _is_line_terminator(c):
                    raise JsSyntaxError("Unterminated regex literal", line=start_line, col=start_col)
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    i += 1
                    col += 1
                    closed = True
                    break
                i += 1
                col += 1
            if not closed:
                raise JsSyntaxError("Unterminated regex literal", line=start_line, col=start_col)
            while i < length and _is_ident_cont(source[i]):
                i += 1
                col += 1
            _emit_code("regex", source[start:i], start_line, start_col)
            continue

        # Private identifier (`#field`).
        if ch == "#" and nxt and (_is_ident_start(nxt) or nxt == "\\"):
            i += 1
            col += 1
            if source[i] == "\\":
                decoded, next_i = _consume_unicode_escape(source, i, line, col)
                if not _is_ident_start(decoded):
                    raise JsSyntaxError("Invalid private identifier start", line=start_line, col=start_col)
                col += next_i - i
                i = next_i
            else:
                i += 1
                col += 1
            while i < length:
                if source[i] == "\\":
                    decoded, next_i = _consume_unicode_escape(source, i, line, col)
                    if not _is_ident_cont(decoded):
                        raise JsSyntaxError("Invalid private identifier escape", line=line, col=col)
                    col += next_i - i
                    i = next_i
                elif _is_ident_cont(source[i]):
                    i += 1
                    col += 1
                else:
                    break
            _emit_code("private", source[start:i], start_line, start_col)
            continue

        # Identifier or keyword (including ES2022 Unicode escapes).
        if _is_ident_start(ch) or (ch == "\\" and nxt == "u"):
            if ch == "\\":
                decoded, next_i = _consume_unicode_escape(source, i, line, col)
                if not _is_ident_start(decoded):
                    raise JsSyntaxError("Invalid identifier start escape", line=start_line, col=start_col)
                col += next_i - i
                i = next_i
            else:
                i += 1
                col += 1
            while i < length:
                if source[i] == "\\":
                    decoded, next_i = _consume_unicode_escape(source, i, line, col)
                    if not _is_ident_cont(decoded):
                        raise JsSyntaxError("Invalid identifier escape", line=line, col=col)
                    col += next_i - i
                    i = next_i
                elif _is_ident_cont(source[i]):
                    i += 1
                    col += 1
                else:
                    break
            _emit_code("ident", source[start:i], start_line, start_col)
            continue

        # Numeric literals (hex, binary, octal, decimal, float, exponent, numeric separators, BigInt).
        if ch in _DEC_DIGITS or (ch == "." and nxt in _DEC_DIGITS):
            if ch == "0" and nxt in ("x", "X"):
                i += 2
                col += 2
                while i < length and (source[i] in _HEX_DIGITS or source[i] == "_"):
                    i += 1
                    col += 1
                if i < length and source[i] == "n":
                    i += 1
                    col += 1
            elif ch == "0" and nxt in ("b", "B"):
                i += 2
                col += 2
                while i < length and (source[i] in _BIN_DIGITS or source[i] == "_"):
                    i += 1
                    col += 1
                if i < length and source[i] == "n":
                    i += 1
                    col += 1
            elif ch == "0" and nxt in ("o", "O"):
                i += 2
                col += 2
                while i < length and (source[i] in _OCT_DIGITS or source[i] == "_"):
                    i += 1
                    col += 1
                if i < length and source[i] == "n":
                    i += 1
                    col += 1
            else:
                if ch == ".":
                    i += 1
                    col += 1
                    while i < length and (source[i] in _DEC_DIGITS or source[i] == "_"):
                        i += 1
                        col += 1
                else:
                    while i < length and (source[i] in _DEC_DIGITS or source[i] == "_"):
                        i += 1
                        col += 1
                    if i < length and source[i] == ".":
                        i += 1
                        col += 1
                        while i < length and (source[i] in _DEC_DIGITS or source[i] == "_"):
                            i += 1
                            col += 1
                if i < length and source[i] in ("e", "E"):
                    exp_j = i + 1
                    if exp_j < length and source[exp_j] in ("+", "-"):
                        exp_j += 1
                    if exp_j < length and source[exp_j] in _DEC_DIGITS:
                        col += exp_j - i
                        i = exp_j
                        while i < length and (source[i] in _DEC_DIGITS or source[i] == "_"):
                            i += 1
                            col += 1
                if i < length and source[i] == "n":
                    i += 1
                    col += 1
            _emit_code("number", source[start:i], start_line, start_col)
            continue

        # Multi-character and single-character punctuators.
        matched: str | None = None
        for op in MULTI_CHAR_PUNCTS:
            if source.startswith(op, i):
                # ES2022: `?.` followed by a decimal digit is conditional `?` + `.digit`, not optional chaining.
                if op == "?." and i + 2 < length and source[i + 2] in _DEC_DIGITS:
                    continue
                matched = op
                break
        value = matched if matched is not None else ch
        i += len(value)
        col += len(value)
        is_postfix_bang = value == "!" and not _can_start_regex(start_line)
        class_kw_idx: int | None = None
        func_start_idx: int | None = None
        is_arrow_brace = False
        is_object_brace = False
        is_expr_brace = False
        if value == "{":
            class_kw_idx = _find_class_header_before_brace()
            if class_kw_idx is not None:
                before_cls = _prev_non_comment_before(class_kw_idx)
                is_expr_brace = _is_expression_position_after(
                    before_cls[0] if before_cls is not None else None,
                    allow_arrow=True,
                    allow_export_default=False,
                )
            elif (
                prev_code_idx is not None
                and tokens[prev_code_idx].kind == "punct"
                and tokens[prev_code_idx].value == "=>"
            ):
                is_arrow_brace = True
            elif (
                prev_code_idx is not None
                and tokens[prev_code_idx].kind == "punct"
                and tokens[prev_code_idx].value == ")"
            ):
                func_start_idx = _find_function_header_before_brace(prev_code_idx)
                if func_start_idx is not None:
                    before_fn = _prev_non_comment_before(func_start_idx)
                    is_expr_brace = _is_expression_position_after(
                        before_fn[0] if before_fn is not None else None,
                        allow_arrow=True,
                        allow_export_default=False,
                    )
            else:
                is_object_brace = _is_expression_position_after(
                    prev_code_idx,
                    allow_arrow=False,
                    allow_export_default=True,
                )
                is_expr_brace = is_object_brace

        tok_idx = _emit_code("punct", value, start_line, start_col)
        if is_postfix_bang:
            postfix_bangs.add(tok_idx)
        if class_kw_idx is not None:
            class_body_braces.add(tok_idx)
            class_open_to_kw[tok_idx] = class_kw_idx
        if func_start_idx is not None and is_expr_brace:
            func_open_to_start[tok_idx] = func_start_idx
        if is_arrow_brace:
            arrow_open_braces.add(tok_idx)
        if is_object_brace:
            object_literal_braces.add(tok_idx)
        if is_expr_brace:
            expr_open_braces.add(tok_idx)

        if value in ("(", "[", "{"):
            if value == "{":
                brace_depth += 1
                brace_stack.append(tok_idx)
            delim_stack.append((value, tok_idx, start_line, start_col))
        elif value in (")", "]", "}"):
            expected = "(" if value == ")" else ("[" if value == "]" else "{")
            if not delim_stack or delim_stack[-1][0] != expected:
                if check_balance:
                    raise JsSyntaxError(f"Unbalanced delimiter '{value}'", line=start_line, col=start_col)
            else:
                _, open_idx, _, _ = delim_stack.pop()
                if value == "}":
                    brace_depth -= 1
                    if brace_stack:
                        brace_stack.pop()
                    enclosing_brace[tok_idx] = brace_stack[-1] if brace_stack else None
                    if open_idx in expr_open_braces:
                        expr_close_braces.add(tok_idx)
                    if open_idx in arrow_open_braces:
                        arrow_close_braces.add(tok_idx)
                pairs[open_idx] = tok_idx
                close_to_open[tok_idx] = open_idx
                if value == ")":
                    before_open_pair = _prev_non_comment_before(open_idx)
                    if (
                        before_open_pair is not None
                        and before_open_pair[1].kind == "ident"
                        and decode_js_ident(before_open_pair[1].value) in _STATEMENT_HEADER_KEYWORDS
                    ):
                        before_kw_pair = _prev_non_comment_before(before_open_pair[0])
                        if before_kw_pair is None or not (
                            before_kw_pair[1].kind == "punct" and before_kw_pair[1].value in (".", "?.")
                        ):
                            statement_header_close_parens.add(tok_idx)

    if template_brace_depths:
        _, _, unclosed_line, unclosed_col = next(
            (entry for entry in reversed(delim_stack) if entry[0] == "${"), ("${", -1, line, col)
        )
        raise JsSyntaxError("Unclosed template interpolation", line=unclosed_line, col=unclosed_col)
    if check_balance and delim_stack:
        open_delim, _, unclosed_line, unclosed_col = delim_stack[-1]
        raise JsSyntaxError(f"Unclosed delimiter '{open_delim}'", line=unclosed_line, col=unclosed_col)

    return tokens, pairs, class_body_braces, object_literal_braces, enclosing_brace


def lex_js(
    source: str,
    *,
    include_comments: bool = False,
    check_balance: bool = True,
) -> tuple[list[JsToken], dict[int, int]]:
    """Lex ES2022 JS/TS source into ``(tokens, pairs)`` with exact 1-based line/column spans.

    ``pairs`` maps the token index of each opening ``(``, ``[``, ``{`` to its matching closing
    token index. Fails closed with ``JsSyntaxError`` on unterminated comments, strings, templates,
    regex literals, invalid identifier escapes, or (when ``check_balance=True``) unbalanced delimiters.
    """
    tokens, pairs, _, _, _ = _lex_js_internal(
        source, include_comments=include_comments, check_balance=check_balance
    )
    return tokens, pairs


def tokenize_js(
    source: str,
    *,
    include_comments: bool = False,
    check_balance: bool = True,
) -> list[JsToken]:
    """Lex ES2022 JS/TS source and return the flat list of ``JsToken`` objects."""
    tokens, _ = lex_js(source, include_comments=include_comments, check_balance=check_balance)
    return tokens


# --- Shared token-stream navigation helpers ---


def _tok_at(tokens: Sequence[JsToken], index: int) -> JsToken | None:
    if 0 <= index < len(tokens):
        return tokens[index]
    return None


def _ident_name(tok: JsToken | None) -> str | None:
    if tok is None or tok.kind != "ident":
        return None
    return decode_js_ident(tok.value)


def _static_string_value(tok: JsToken | None) -> str | None:
    if tok is None:
        return None
    if tok.kind == "string":
        return decode_js_string(tok.value)
    if tok.kind == "template":
        return decode_js_template(tok.value)
    return None


def _find_first_top_level_comma(tokens: Sequence[JsToken], pairs: Mapping[int, int], start: int, end: int) -> int:
    i = start
    while i < end:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value == ",":
            return i
        if tok.kind == "punct" and tok.value in ("(", "[", "{"):
            i = pairs.get(i, i) + 1
            continue
        i += 1
    return end


def _last_top_level_comma_start(tokens: Sequence[JsToken], pairs: Mapping[int, int], start: int, end: int) -> int:
    """Return the token index immediately after the last top-level comma in ``[start, end)`` (or ``start``)."""
    last_start = start
    i = start
    while i < end:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value == ",":
            last_start = i + 1
            i += 1
            continue
        if tok.kind == "punct" and tok.value in ("(", "[", "{"):
            i = pairs.get(i, i) + 1
            continue
        i += 1
    return last_start


def _slice_source_span(source: str, start_tok: JsToken, end_tok: JsToken) -> str:
    """Return the exact source text from ``start_tok`` through ``end_tok`` using ES2022 line terminators."""
    i = 1 if source.startswith("\ufeff") else 0
    length = len(source)
    cur_line = 1
    start_offset: int | None = None
    end_offset: int | None = None
    while cur_line <= end_tok.end_line:
        line_start = i
        if cur_line == start_tok.line:
            start_offset = line_start + start_tok.col - 1
        if cur_line == end_tok.end_line:
            end_offset = line_start + end_tok.end_col - 1
            break
        while i < length and not _is_line_terminator(source[i]):
            i += 1
        if i >= length:
            break
        if source[i] == "\r" and i + 1 < length and source[i + 1] == "\n":
            i += 2
        else:
            i += 1
        cur_line += 1
    if start_offset is None or end_offset is None:
        return ""
    return source[start_offset:end_offset].strip()


def _is_method_declaration(
    tokens: Sequence[JsToken],
    ident_idx: int,
    close_paren_idx: int,
    class_body_braces: set[int],
    object_literal_braces: set[int],
    enclosing_brace: Sequence[int | None],
) -> bool:
    """Return True if ``ident(...) {`` is a class or object-literal method declaration."""
    after = _tok_at(tokens, close_paren_idx + 1)
    if after is None or after.kind != "punct" or after.value != "{":
        return False
    encl = enclosing_brace[ident_idx]
    if encl is None:
        return False
    prev = _tok_at(tokens, ident_idx - 1)
    if encl in class_body_braces:
        if prev is None:
            return True
        if prev.kind == "punct" and prev.value in ("{", ";", "}", "*"):
            return True
        if _ident_name(prev) in ("static", "async", "get", "set"):
            return True
        if prev.end_line < tokens[ident_idx].line and not (
            prev.kind == "punct" and prev.value not in (")", "]", "}")
        ):
            return True
        return False
    if encl in object_literal_braces:
        if prev is None or (prev.kind == "punct" and prev.value in ("{", ",")):
            return True
        if prev.kind == "punct" and prev.value == "*":
            before_star = _tok_at(tokens, ident_idx - 2)
            if (
                before_star is None
                or (before_star.kind == "punct" and before_star.value in ("{", ","))
                or (_ident_name(before_star) == "async" and before_star.end_line == prev.line)
            ):
                return True
        if _ident_name(prev) in ("async", "get", "set"):
            before_mod = _tok_at(tokens, ident_idx - 2)
            if before_mod is None or (before_mod.kind == "punct" and before_mod.value in ("{", ",")):
                if _ident_name(prev) != "async" or prev.end_line == tokens[ident_idx].line:
                    return True
    return False


# --- Security sink scanner (tools/security_policy.py) ---


def scan_js_sinks(source: str) -> list[dict[str, Any]]:
    """Scan JS/TS source for executable DOM HTML writes and dynamic code execution sinks.

    Returns findings ``[{"rule": str, "line": int, "col": int}, ...]`` with exact 1-based positions.
    Comments, string literals, and regex literals never trigger findings, while live expressions inside
    template interpolations (`` `${eval(x)}` ``), multiline calls, optional chaining, Unicode escapes,
    and bracket-indexed property accesses (``el['innerHTML'] = x``, ``window['eval'](x)``) are caught.
    """
    tokens, pairs, class_body_braces, object_literal_braces, enclosing_brace = _lex_js_internal(source)
    if not tokens:
        return []

    length = len(tokens)
    close_to_open: dict[int, int] = {close_i: open_i for open_i, close_i in pairs.items()}
    findings: list[dict[str, Any]] = []

    def _is_statement_header_close_paren(close_idx: int) -> bool:
        open_p = close_to_open.get(close_idx)
        if open_p is None:
            return False
        before = _tok_at(tokens, open_p - 1)
        if before is None or _ident_name(before) not in _STATEMENT_HEADER_KEYWORDS:
            return False
        before_kw = _tok_at(tokens, open_p - 2)
        return before_kw is None or not (before_kw.kind == "punct" and before_kw.value in (".", "?."))

    def _is_grouping_paren(open_idx: int) -> bool:
        prev = _tok_at(tokens, open_idx - 1)
        if prev is None:
            return True
        if prev.kind in _NON_GROUPING_PAREN_PREDECESSOR_KINDS:
            return False
        if prev.kind == "ident":
            return _ident_name(prev) in _NON_CALL_KEYWORDS and _ident_name(prev) not in (
                "if",
                "while",
                "for",
                "switch",
                "catch",
                "with",
                "function",
                "import",
            )
        if prev.kind == "punct":
            if prev.value == ")":
                return _is_statement_header_close_paren(open_idx - 1)
            return prev.value not in ("]", "?.")
        return True

    def _unwrap_grouping(end_idx: int) -> int:
        cur = end_idx
        while cur >= 0 and tokens[cur].kind == "punct" and tokens[cur].value == ")":
            open_p = close_to_open.get(cur)
            if open_p is None or not _is_grouping_paren(open_p):
                break
            inner_start = _last_top_level_comma_start(tokens, pairs, open_p + 1, cur)
            inner_end = cur - 1
            if inner_end < inner_start:
                break
            cur = inner_end
        return cur

    def _extract_bracket_key(close_bracket_idx: int) -> tuple[str | None, JsToken | None, int | None]:
        """If ``close_bracket_idx`` closes a member subscript ``recv[static_str]``, return ``(name, tok, recv_end)``."""
        open_b = close_to_open.get(close_bracket_idx)
        if open_b is None:
            return None, None, None
        before = _tok_at(tokens, open_b - 1)
        if before is None:
            return None, None, None
        recv_end = open_b - 1
        if before.kind == "punct" and before.value == "?.":
            recv_end = open_b - 2
            before = _tok_at(tokens, recv_end)
            if before is None:
                return None, None, None
        if not (
            before.kind in _MEMBER_RECEIVER_KINDS
            or (before.kind == "punct" and before.value in (")", "]", "!"))
        ):
            return None, None, None
        # Inside `[ ... ]`: unwrap optional grouping parens and fold constant string/template concatenations.
        inner_start = open_b + 1
        inner_end = close_bracket_idx - 1
        while (
            inner_start < inner_end
            and tokens[inner_start].kind == "punct"
            and tokens[inner_start].value == "("
            and pairs.get(inner_start) == inner_end
        ):
            inner_start += 1
            inner_end -= 1
        if inner_start > inner_end:
            return None, None, None
        if inner_start == inner_end:
            key_tok = tokens[inner_start]
            key_val = _static_string_value(key_tok)
            if key_val is None:
                return None, None, None
            return key_val, key_tok, recv_end
        # Fold `'inner' + 'HTML'` constant string concatenations.
        parts: list[str] = []
        first_tok = tokens[inner_start]
        cur = inner_start
        while cur <= inner_end:
            val = _static_string_value(tokens[cur])
            if val is None:
                return None, None, None
            parts.append(val)
            cur += 1
            if cur <= inner_end:
                if not (tokens[cur].kind == "punct" and tokens[cur].value == "+") or cur == inner_end:
                    return None, None, None
                cur += 1
        return "".join(parts), first_tok, recv_end

    def _is_global_expr(end_idx: int) -> bool:
        cur = _unwrap_grouping(end_idx)
        if cur < 0:
            return False
        tok = tokens[cur]
        if tok.kind == "punct" and tok.value == "!":
            return _is_global_expr(cur - 1)
        if tok.kind == "ident" and _ident_name(tok) in _GLOBAL_OBJECTS:
            prev = _tok_at(tokens, cur - 1)
            if prev is not None and prev.kind == "punct" and prev.value in (".", "?."):
                return _is_global_expr(cur - 2)
            return True
        if tok.kind == "punct" and tok.value == "]":
            key, _, recv_end = _extract_bracket_key(cur)
            if key in _GLOBAL_OBJECTS and recv_end is not None:
                return _is_global_expr(recv_end)
        return False

    def _is_document_expr(end_idx: int) -> bool:
        cur = _unwrap_grouping(end_idx)
        if cur < 0:
            return False
        tok = tokens[cur]
        if tok.kind == "punct" and tok.value == "!":
            return _is_document_expr(cur - 1)
        if tok.kind == "ident" and _ident_name(tok) == "document":
            return True
        if tok.kind == "punct" and tok.value == "]":
            key, _, recv_end = _extract_bracket_key(cur)
            if key == "document" and recv_end is not None:
                return True
        return False

    def _is_bare_declaration(ident_idx: int, close_paren_idx: int) -> bool:
        after = _tok_at(tokens, close_paren_idx + 1)
        if after is None or after.kind != "punct" or after.value != "{":
            return False
        prev = _tok_at(tokens, ident_idx - 1)
        if prev is not None:
            prev_name = _ident_name(prev)
            if prev_name == "function":
                before_fn = _tok_at(tokens, ident_idx - 2)
                if before_fn is None or not (before_fn.kind == "punct" and before_fn.value in (".", "?.")):
                    return True
            if prev.kind == "punct" and prev.value == "*":
                prev2 = _tok_at(tokens, ident_idx - 2)
                if _ident_name(prev2) == "function":
                    before_fn = _tok_at(tokens, ident_idx - 3)
                    if before_fn is None or not (before_fn.kind == "punct" and before_fn.value in (".", "?.")):
                        return True
        return _is_method_declaration(
            tokens,
            ident_idx,
            close_paren_idx,
            class_body_braces,
            object_literal_braces,
            enclosing_brace,
        )

    def _first_arg_is_string_or_template(call_open_idx: int, close_paren_idx: int) -> bool:
        arg_start = call_open_idx + 1
        if arg_start >= close_paren_idx:
            return False
        arg_end = _find_first_top_level_comma(tokens, pairs, arg_start, close_paren_idx) - 1
        while (
            arg_start < arg_end
            and tokens[arg_start].kind == "punct"
            and tokens[arg_start].value == "("
            and pairs.get(arg_start) == arg_end
        ):
            arg_start += 1
            arg_end -= 1
        if arg_start > arg_end:
            return False
        if tokens[arg_start].kind in ("string", "template", "template_head"):
            return True
        if _ident_name(tokens[arg_start]) in ("function", "async"):
            return False
        # Check for top-level string/template operands (e.g. `x + '()'`), excluding arrow functions (`() => 'a'`).
        cur = arg_start
        has_top_level_string = False
        while cur <= arg_end:
            t = tokens[cur]
            if t.kind == "punct" and t.value == "=>":
                return False
            if t.kind == "punct" and t.value in ("(", "[", "{"):
                cur = pairs.get(cur, cur) + 1
                continue
            if t.kind in ("string", "template", "template_head"):
                has_top_level_string = True
            cur += 1
        return has_top_level_string

    def _resolve_code_exec_ref(end_idx: int) -> tuple[str, JsToken] | None:
        """If expression ending at ``end_idx`` refers to ``eval`` or ``Function``, return ``(kind, token)``."""
        cur = _unwrap_grouping(end_idx)
        if cur < 0:
            return None
        tok = tokens[cur]
        if tok.kind == "punct" and tok.value == "!":
            return _resolve_code_exec_ref(cur - 1)
        if tok.kind == "ident":
            name = _ident_name(tok)
            if name in ("eval", "Function"):
                prev = _tok_at(tokens, cur - 1)
                if prev is not None and prev.kind == "punct" and prev.value in (".", "?."):
                    if _is_global_expr(cur - 2):
                        return name, tok
                    return None
                return name, tok
        if tok.kind == "punct" and tok.value == "]":
            key, key_tok, recv_end = _extract_bracket_key(cur)
            if key in ("eval", "Function") and key_tok is not None and recv_end is not None:
                if _is_global_expr(recv_end):
                    return key, key_tok
        return None

    for idx, tok in enumerate(tokens):
        # 1. DOM HTML property assignments: `.innerHTML =`, `?.outerHTML +=`, `['srcdoc'] =`, `(el.innerHTML) =`
        if tok.kind == "punct" and tok.value in _ASSIGN_OPS:
            lhs_end = _unwrap_grouping(idx - 1)
            if lhs_end >= 0 and tokens[lhs_end].kind == "punct" and tokens[lhs_end].value == "!":
                lhs_end = _unwrap_grouping(lhs_end - 1)
            if lhs_end >= 0:
                lhs_tok = tokens[lhs_end]
                if lhs_tok.kind == "ident" and _ident_name(lhs_tok) in _DOM_HTML_WRITE_PROPS:
                    prev = _tok_at(tokens, lhs_end - 1)
                    if prev is not None and prev.kind == "punct" and prev.value in (".", "?."):
                        findings.append({"rule": "dom-html-write", "line": lhs_tok.line, "col": lhs_tok.col})
                elif lhs_tok.kind == "punct" and lhs_tok.value == "]":
                    key, key_tok, _ = _extract_bracket_key(lhs_end)
                    if key in _DOM_HTML_WRITE_PROPS and key_tok is not None:
                        findings.append({"rule": "dom-html-write", "line": key_tok.line, "col": key_tok.col})
            continue

        # 2. Tagged template invocation on `Function` (``Function`return 1` `` or ``window['Function']`return 1` ``).
        if tok.kind in ("template", "template_head") and idx > 0:
            ref = _resolve_code_exec_ref(idx - 1)
            if ref is not None and ref[0] == "Function":
                findings.append({"rule": "javascript-code-execution", "line": ref[1].line, "col": ref[1].col})
            continue

        # 3. Call expressions: `callee(...)` and `callee?.(...)`.
        if tok.kind == "punct" and tok.value == "(":
            close_paren = pairs.get(idx)
            if close_paren is None:
                continue
            after_close = _tok_at(tokens, close_paren + 1)
            if after_close is not None and after_close.kind == "punct" and after_close.value == "=>":
                continue

            callee_end = idx - 1
            if callee_end >= 0 and tokens[callee_end].kind == "punct" and tokens[callee_end].value == "?.":
                callee_end -= 1
            if callee_end >= 0 and tokens[callee_end].kind == "punct" and tokens[callee_end].value == "!":
                callee_end -= 1
            if callee_end < 0:
                continue

            callee_tok = tokens[callee_end]
            # Reject grouping parens and control-flow headers.
            if callee_tok.kind == "ident" and _ident_name(callee_tok) in _NON_CALL_KEYWORDS:
                continue
            if callee_tok.kind == "punct" and callee_tok.value not in (")", "]"):
                continue

            target_idx = _unwrap_grouping(callee_end)
            if target_idx < 0:
                continue
            target = tokens[target_idx]

            # 3a. Dot / optional-chaining member call: `recv.method(...)` / `recv?.method(...)`
            prev_target = _tok_at(tokens, target_idx - 1)
            if (
                target.kind == "ident"
                and prev_target is not None
                and prev_target.kind == "punct"
                and prev_target.value in (".", "?.")
            ):
                method_name = _ident_name(target)
                recv_end = target_idx - 2
                if method_name in _DOM_HTML_CALL_METHODS:
                    findings.append({"rule": "dom-html-write", "line": target.line, "col": target.col})
                elif method_name in _DOC_WRITE_METHODS and _is_document_expr(recv_end):
                    findings.append({"rule": "dom-html-write", "line": target.line, "col": target.col})
                elif method_name in ("eval", "Function") and _is_global_expr(recv_end):
                    findings.append({"rule": "javascript-code-execution", "line": target.line, "col": target.col})
                elif (
                    method_name in _TIMER_FUNCTIONS
                    and _is_global_expr(recv_end)
                    and _first_arg_is_string_or_template(idx, close_paren)
                ):
                    findings.append({"rule": "javascript-code-execution", "line": target.line, "col": target.col})
                elif method_name in ("call", "apply", "bind"):
                    ref = _resolve_code_exec_ref(recv_end)
                    if ref is not None:
                        findings.append(
                            {"rule": "javascript-code-execution", "line": ref[1].line, "col": ref[1].col}
                        )
                continue

            # 3b. Bracket member call: `recv['method'](...)` / `recv?.['method'](...)`
            if target.kind == "punct" and target.value == "]":
                key, key_tok, recv_end = _extract_bracket_key(target_idx)
                if key is not None and key_tok is not None and recv_end is not None:
                    if key in _DOM_HTML_CALL_METHODS:
                        findings.append({"rule": "dom-html-write", "line": key_tok.line, "col": key_tok.col})
                    elif key in _DOC_WRITE_METHODS and _is_document_expr(recv_end):
                        findings.append({"rule": "dom-html-write", "line": key_tok.line, "col": key_tok.col})
                    elif key in ("eval", "Function") and _is_global_expr(recv_end):
                        findings.append(
                            {"rule": "javascript-code-execution", "line": key_tok.line, "col": key_tok.col}
                        )
                    elif (
                        key in _TIMER_FUNCTIONS
                        and _is_global_expr(recv_end)
                        and _first_arg_is_string_or_template(idx, close_paren)
                    ):
                        findings.append(
                            {"rule": "javascript-code-execution", "line": key_tok.line, "col": key_tok.col}
                        )
                    elif key in ("call", "apply", "bind"):
                        ref = _resolve_code_exec_ref(recv_end)
                        if ref is not None:
                            findings.append(
                                {"rule": "javascript-code-execution", "line": ref[1].line, "col": ref[1].col}
                            )
                continue

            # 3c. Bare identifier call: `eval(...)`, `new Function(...)`, `Function(...)`, `setTimeout('...', ...)`,
            # or parenthesized indirect call `(0, eval)(...)`.
            if target.kind == "ident":
                if target_idx == callee_end and _is_bare_declaration(target_idx, close_paren):
                    continue
                name = _ident_name(target)
                if name in ("eval", "Function"):
                    findings.append({"rule": "javascript-code-execution", "line": target.line, "col": target.col})
                elif name in _TIMER_FUNCTIONS and _first_arg_is_string_or_template(idx, close_paren):
                    findings.append({"rule": "javascript-code-execution", "line": target.line, "col": target.col})

    findings.sort(key=lambda item: (item["line"], item["col"], item["rule"]))
    return findings


# --- ES module specifier extractor (tools/recipe_imports.py) ---


def extract_module_specifiers(source: str) -> list[dict[str, Any]]:
    """Extract static ``import``, bare ``import``, re-export ``export ... from``, and dynamic ``import()`` specifiers.

    Returns a list of ``{"kind": "import"|"export"|"dynamic", "specifier": str|None, "line": int}``
    in source order. For dynamic ``import(expr)`` with a non-literal argument, ``specifier`` is ``None``
    and ``raw`` holds the source text of the first argument expression.
    """
    tokens, pairs, class_body_braces, object_literal_braces, enclosing_brace = _lex_js_internal(source)
    if not tokens:
        return []

    length = len(tokens)
    specifiers: list[dict[str, Any]] = []
    brace_depth = 0
    i = 0

    while i < length:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value == "{":
            brace_depth += 1
            i += 1
            continue
        if tok.kind == "punct" and tok.value == "}":
            brace_depth = max(0, brace_depth - 1)
            i += 1
            continue

        name = _ident_name(tok)
        prev = _tok_at(tokens, i - 1)
        is_member = prev is not None and prev.kind == "punct" and prev.value in (".", "?.")

        # Dynamic `import(...)` at any nesting depth.
        if name == "import" and not is_member:
            nxt = _tok_at(tokens, i + 1)
            if nxt is not None and nxt.kind == "punct" and nxt.value == "(":
                close_paren = pairs.get(i + 1)
                is_decl = close_paren is not None and _is_method_declaration(
                    tokens,
                    i,
                    close_paren,
                    class_body_braces,
                    object_literal_braces,
                    enclosing_brace,
                )
                if not is_decl and close_paren is not None:
                    arg_start = i + 2
                    arg_end = _find_first_top_level_comma(tokens, pairs, arg_start, close_paren) - 1
                    raw_arg_start = arg_start
                    raw_arg_end = arg_end
                    while (
                        arg_start < arg_end
                        and tokens[arg_start].kind == "punct"
                        and tokens[arg_start].value == "("
                        and pairs.get(arg_start) == arg_end
                    ):
                        arg_start += 1
                        arg_end -= 1
                    spec: str | None = None
                    if arg_start == arg_end:
                        spec = _static_string_value(tokens[arg_start])
                    entry: dict[str, Any] = {"kind": "dynamic", "specifier": spec, "line": tok.line}
                    if spec is None:
                        entry["raw"] = (
                            _slice_source_span(source, tokens[raw_arg_start], tokens[raw_arg_end])
                            if raw_arg_start <= raw_arg_end
                            else ""
                        )
                    specifiers.append(entry)
                i += 1
                continue

            # Top-level static `import` declaration.
            if brace_depth == 0:
                if nxt is not None and nxt.kind == "punct" and nxt.value == ".":
                    i += 1
                    continue
                if nxt is not None and nxt.kind == "string":
                    specifiers.append(
                        {"kind": "import", "specifier": decode_js_string(nxt.value), "line": nxt.line}
                    )
                    i += 2
                    continue
                cur = i + 1
                while cur < length:
                    c_tok = tokens[cur]
                    if c_tok.kind == "punct" and c_tok.value == ";":
                        break
                    if c_tok.kind == "punct" and c_tok.value == "{":
                        cur = pairs.get(cur, cur) + 1
                        continue
                    if _ident_name(c_tok) == "from":
                        spec_tok = _tok_at(tokens, cur + 1)
                        if spec_tok is not None and spec_tok.kind == "string":
                            specifiers.append(
                                {
                                    "kind": "import",
                                    "specifier": decode_js_string(spec_tok.value),
                                    "line": spec_tok.line,
                                }
                            )
                            cur += 2
                        break
                    cur += 1
                i = cur
                continue

        # Top-level `export ... from '...'` re-export declaration.
        if name == "export" and not is_member and brace_depth == 0:
            cur = i + 1
            cur_tok = _tok_at(tokens, cur)
            if _ident_name(cur_tok) == "type":
                peek = _tok_at(tokens, cur + 1)
                if peek is not None and peek.kind == "punct" and peek.value in ("{", "*"):
                    cur += 1
                    cur_tok = peek
            if cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "*":
                cur += 1
                if _ident_name(_tok_at(tokens, cur)) == "as":
                    cur += 2
                if _ident_name(_tok_at(tokens, cur)) == "from":
                    spec_tok = _tok_at(tokens, cur + 1)
                    if spec_tok is not None and spec_tok.kind == "string":
                        specifiers.append(
                            {
                                "kind": "export",
                                "specifier": decode_js_string(spec_tok.value),
                                "line": spec_tok.line,
                            }
                        )
                        i = cur + 2
                        continue
            elif cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "{":
                close_b = pairs.get(cur)
                if close_b is not None:
                    if _ident_name(_tok_at(tokens, close_b + 1)) == "from":
                        spec_tok = _tok_at(tokens, close_b + 2)
                        if spec_tok is not None and spec_tok.kind == "string":
                            specifiers.append(
                                {
                                    "kind": "export",
                                    "specifier": decode_js_string(spec_tok.value),
                                    "line": spec_tok.line,
                                }
                            )
                            i = close_b + 3
                            continue

        i += 1

    return specifiers


# --- Export & declaration name extractors (tools/js_duplication.py) ---


def extract_exported_declaration_names(source: str) -> list[str]:
    """Return top-level names declared with ``export [async] function[*]|const|let|var|class``."""
    tokens, pairs = lex_js(source)
    names: list[str] = []
    length = len(tokens)
    i = 0

    while i < length:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        if _ident_name(tok) == "export":
            cur = i + 1
            cur_tok = _tok_at(tokens, cur)
            if _ident_name(cur_tok) == "async":
                nxt_tok = _tok_at(tokens, cur + 1)
                if _ident_name(nxt_tok) == "function":
                    cur += 1
                    cur_tok = nxt_tok
            cur_name = _ident_name(cur_tok)
            if cur_name == "function":
                cur += 1
                if _tok_at(tokens, cur) is not None and tokens[cur].kind == "punct" and tokens[cur].value == "*":
                    cur += 1
                ident = _tok_at(tokens, cur)
                if ident is not None and ident.kind == "ident":
                    names.append(decode_js_ident(ident.value))
                i = cur + 1
                continue
            if cur_name == "class":
                ident = _tok_at(tokens, cur + 1)
                if ident is not None and ident.kind == "ident" and _ident_name(ident) != "extends":
                    names.append(decode_js_ident(ident.value))
                i = cur + 1
                continue
            if cur_name in ("const", "let", "var"):
                cur += 1
                while cur < length:
                    b_tok = _tok_at(tokens, cur)
                    if b_tok is None:
                        break
                    if b_tok.kind == "ident":
                        names.append(decode_js_ident(b_tok.value))
                        cur += 1
                    elif b_tok.kind == "punct" and b_tok.value in ("{", "["):
                        cur = pairs.get(cur, cur) + 1
                    else:
                        break
                    eq = _tok_at(tokens, cur)
                    if eq is not None and eq.kind == "punct" and eq.value == "=":
                        cur += 1
                        cur = _consume_js_declarator_init(tokens, pairs, cur, length)
                    sep = _tok_at(tokens, cur)
                    if sep is not None and sep.kind == "punct" and sep.value == ",":
                        cur += 1
                        continue
                    break
                i = cur
                continue
        i += 1

    return names


def extract_declared_names(source: str) -> dict[str, int]:
    """Return ``{name: first_line}`` for every ``function[*]``, ``class``, or ``const|let|var`` declaration."""
    tokens, pairs = lex_js(source)
    declared: dict[str, int] = {}
    length = len(tokens)
    i = 0

    def _record(name: str, line_no: int) -> None:
        if name not in declared:
            declared[name] = line_no

    while i < length:
        tok = tokens[i]
        prev = _tok_at(tokens, i - 1)
        is_member = prev is not None and prev.kind == "punct" and prev.value in (".", "?.")
        if is_member:
            i += 1
            continue
        kw = _ident_name(tok)
        if kw == "function":
            cur = i + 1
            if _tok_at(tokens, cur) is not None and tokens[cur].kind == "punct" and tokens[cur].value == "*":
                cur += 1
            ident = _tok_at(tokens, cur)
            if ident is not None and ident.kind == "ident":
                _record(decode_js_ident(ident.value), tok.line)
                i = cur + 1
                continue
        elif kw == "class":
            ident = _tok_at(tokens, i + 1)
            if ident is not None and ident.kind == "ident" and _ident_name(ident) != "extends":
                _record(decode_js_ident(ident.value), tok.line)
                i += 2
                continue
        elif kw in ("const", "let", "var"):
            cur = i + 1
            while cur < length:
                b_tok = _tok_at(tokens, cur)
                if b_tok is None:
                    break
                if b_tok.kind == "ident":
                    _record(decode_js_ident(b_tok.value), b_tok.line)
                    cur += 1
                elif b_tok.kind == "punct" and b_tok.value in ("{", "["):
                    cur = pairs.get(cur, cur) + 1
                else:
                    break
                eq = _tok_at(tokens, cur)
                if eq is not None and eq.kind == "punct" and eq.value == "=":
                    cur += 1
                    cur = _consume_js_declarator_init(tokens, pairs, cur, length)
                sep = _tok_at(tokens, cur)
                if sep is not None and sep.kind == "punct" and sep.value == ",":
                    cur += 1
                    continue
                break
            i += 1
            continue
        i += 1

    return declared


# --- Stimulus controller & shared JS module surface extractors (tools/readme_pairing.py) ---


def _js_needs_space(prev: JsToken, curr: JsToken) -> bool:
    p = prev.value
    c = curr.value
    if prev.kind in ("template_head", "template_middle") or curr.kind in ("template_middle", "template_tail"):
        return False
    if curr.kind == "punct" and c in _JS_NO_SPACE_BEFORE_CURR:
        return False
    if prev.kind == "punct" and p in _JS_NO_SPACE_AFTER_PREV:
        return False
    if curr.kind == "punct" and c == "(":
        if prev.kind == "ident" and p not in _JS_SPACE_BEFORE_PAREN_KEYWORDS:
            return False
        if prev.kind == "private" or (prev.kind == "punct" and p in (")", "]", "*")):
            return False
    if curr.kind == "punct" and c == "[" and (
        prev.kind in ("ident", "private") or (prev.kind == "punct" and p in (")", "]"))
    ):
        return False
    if prev.kind == "punct" and p == "*" and (
        curr.kind in ("ident", "private") or (curr.kind == "punct" and c == "[")
    ):
        return False
    return True


def _format_js_tokens(token_slice: Sequence[JsToken]) -> str:
    filtered: list[JsToken] = []
    length = len(token_slice)
    for i, tok in enumerate(token_slice):
        nxt = token_slice[i + 1] if i + 1 < length else None
        if (
            tok.kind == "punct"
            and tok.value == ","
            and nxt is not None
            and nxt.kind == "punct"
            and nxt.value in (")", "]", "}")
        ):
            continue
        filtered.append(tok)

    parts: list[str] = []
    prev: JsToken | None = None
    for curr in filtered:
        if prev is not None and _js_needs_space(prev, curr):
            parts.append(" ")
        parts.append(curr.value)
        prev = curr
    return "".join(parts)


def _summarize_js_initializer(
    init_tokens: Sequence[JsToken],
    pairs_offset: int,
    pairs: Mapping[int, int],
    include_literals_and_collections: bool = False,
) -> str:
    if not init_tokens:
        return ""
    if len(init_tokens) == 1:
        t = init_tokens[0]
        if (
            t.kind in ("string", "number", "template")
            or (t.kind == "ident" and t.value in _JS_LITERAL_IDENTS)
        ):
            return f" = {t.value}"

    idx = 0
    tok0 = _tok_at(init_tokens, idx)
    is_async = tok0 is not None and tok0.kind == "ident" and tok0.value == "async"
    if is_async:
        idx += 1

    tok = _tok_at(init_tokens, idx)
    nxt = _tok_at(init_tokens, idx + 1)
    if tok is not None and tok.kind == "punct" and tok.value == "(":
        close_paren_global = pairs.get(pairs_offset + idx)
        if close_paren_global is not None:
            close_paren_local = close_paren_global - pairs_offset
            arrow = _tok_at(init_tokens, close_paren_local + 1)
            if arrow is not None and arrow.kind == "punct" and arrow.value == "=>":
                params = _format_js_tokens(init_tokens[idx : close_paren_local + 1])
                return f" = {'async ' if is_async else ''}{params} =>"
    elif tok is not None and tok.kind == "ident" and nxt is not None and nxt.kind == "punct" and nxt.value == "=>":
        return f" = {'async ' if is_async else ''}({tok.value}) =>"

    if tok is not None and tok.kind == "ident" and tok.value == "function":
        cur = idx + 1
        gen = False
        cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "*":
            gen = True
            cur += 1
            cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok.kind == "ident":
            cur += 1
            cur_tok = _tok_at(init_tokens, cur)
        if cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "(":
            close_paren_global = pairs.get(pairs_offset + cur)
            if close_paren_global is not None:
                close_paren_local = close_paren_global - pairs_offset
                params = _format_js_tokens(init_tokens[cur : close_paren_local + 1])
                return f" = {'async ' if is_async else ''}function{'*' if gen else ''}{params}"

    if include_literals_and_collections:
        first = init_tokens[0]
        if first.kind == "punct" and first.value in ("{", "["):
            close_global = pairs.get(pairs_offset)
            if close_global == pairs_offset + len(init_tokens) - 1:
                return f" = {_format_js_tokens(init_tokens)}"
    return ""


def _consume_js_statement_expr(tokens: Sequence[JsToken], pairs: Mapping[int, int], start: int, limit: int) -> int:
    i = start
    while i < limit:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value == ";":
            break
        if i > start and tok.line > tokens[i - 1].line:
            prev = tokens[i - 1]
            prev_continues = prev.kind in ("punct", "ident") and prev.value in JS_CONTINUATION_PREV
            curr_continues = tok.kind in ("punct", "ident") and tok.value in JS_CONTINUATION_NEXT
            if not prev_continues and not curr_continues:
                break
        if tok.kind == "punct" and tok.value in ("(", "[", "{"):
            close = pairs.get(i)
            if close is None or close >= limit:
                raise JsSyntaxError(f"Unbalanced '{tok.value}' in JS statement", line=tok.line, col=tok.col)
            i = close + 1
            continue
        i += 1
    return i


def _consume_js_declarator_init(tokens: Sequence[JsToken], pairs: Mapping[int, int], start: int, limit: int) -> int:
    i = start
    while i < limit:
        tok = tokens[i]
        if tok.kind == "punct" and tok.value in (",", ";"):
            break
        if i > start and tok.line > tokens[i - 1].line:
            prev = tokens[i - 1]
            prev_continues = prev.kind in ("punct", "ident") and prev.value in JS_CONTINUATION_PREV
            curr_continues = tok.kind in ("punct", "ident") and tok.value in JS_CONTINUATION_NEXT
            if not prev_continues and not curr_continues:
                break
        if tok.kind == "punct" and tok.value in ("(", "[", "{"):
            close = pairs.get(i)
            if close is None or close >= limit:
                raise JsSyntaxError(f"Unbalanced '{tok.value}' in JS initializer", line=tok.line, col=tok.col)
            i = close + 1
            continue
        i += 1
    return i


def _extract_class_members(
    tokens: Sequence[JsToken],
    pairs: Mapping[int, int],
    open_brace_idx: int,
) -> tuple[dict[str, list[str]], list[str]]:
    close_brace_idx = pairs.get(open_brace_idx)
    if close_brace_idx is None:
        brace = tokens[open_brace_idx]
        raise JsSyntaxError("Unclosed JS class body", line=brace.line, col=brace.col)

    stimulus_statics: dict[str, list[str]] = {"values": [], "targets": [], "outlets": [], "classes": []}
    members: list[str] = []
    i = open_brace_idx + 1

    def _is_modifier_followed_by_name(idx: int, allow_newline: bool = True) -> bool:
        nxt = _tok_at(tokens, idx + 1)
        if nxt is None or idx + 1 >= close_brace_idx:
            return False
        if not allow_newline and nxt.line != tokens[idx].line:
            return False
        if nxt.kind == "punct" and nxt.value in ("(", "=", ";", "}"):
            return False
        return True

    while i < close_brace_idx:
        if tokens[i].kind == "punct" and tokens[i].value == ";":
            i += 1
            continue

        nxt_tok = _tok_at(tokens, i + 1)
        if (
            tokens[i].kind == "ident"
            and tokens[i].value == "static"
            and nxt_tok is not None
            and nxt_tok.kind == "punct"
            and nxt_tok.value == "{"
        ):
            end_block = pairs.get(i + 1)
            if end_block is None or end_block >= close_brace_idx:
                raise JsSyntaxError("Unclosed static initialization block", line=nxt_tok.line, col=nxt_tok.col)
            i = end_block + 1
            continue

        is_static = False
        is_async = False
        is_generator = False
        accessor = ""

        if tokens[i].kind == "ident" and tokens[i].value == "static" and _is_modifier_followed_by_name(i, True):
            is_static = True
            i += 1
        tok = _tok_at(tokens, i)
        if tok is not None and tok.kind == "ident" and tok.value == "async" and _is_modifier_followed_by_name(i, False):
            is_async = True
            i += 1
            tok = _tok_at(tokens, i)
        if tok is not None and tok.kind == "punct" and tok.value == "*":
            is_generator = True
            i += 1
            tok = _tok_at(tokens, i)
        if (
            not is_async
            and not is_generator
            and tok is not None
            and tok.kind == "ident"
            and tok.value in ("get", "set")
            and _is_modifier_followed_by_name(i, True)
        ):
            accessor = tok.value
            i += 1

        name_tok = _tok_at(tokens, i)
        if name_tok is None or i >= close_brace_idx:
            end_tok = tokens[close_brace_idx]
            raise JsSyntaxError("Unexpected end of JS class member", line=end_tok.line, col=end_tok.col)
        is_private = False
        if name_tok.kind == "private":
            name = name_tok.value
            is_private = True
            i += 1
        elif name_tok.kind == "ident":
            name = name_tok.value
            is_private = name.startswith("_")
            i += 1
        elif name_tok.kind in ("string", "number"):
            name = name_tok.value
            i += 1
        elif name_tok.kind == "punct" and name_tok.value == "[":
            close_bracket = pairs.get(i)
            if close_bracket is None or close_bracket >= close_brace_idx:
                raise JsSyntaxError("Unclosed computed class member name", line=name_tok.line, col=name_tok.col)
            name = _format_js_tokens(tokens[i : close_bracket + 1])
            i = close_bracket + 1
        else:
            raise JsSyntaxError(
                f"Unexpected token '{name_tok.value}' in JS class body", line=name_tok.line, col=name_tok.col
            )

        after_name = _tok_at(tokens, i)
        if after_name is not None and after_name.kind == "punct" and after_name.value == "(":
            close_paren = pairs.get(i)
            if close_paren is None or close_paren >= close_brace_idx:
                raise JsSyntaxError("Unclosed method parameter list", line=after_name.line, col=after_name.col)
            body_open = close_paren + 1
            body_open_tok = _tok_at(tokens, body_open)
            if body_open_tok is None or body_open_tok.kind != "punct" or body_open_tok.value != "{":
                raise JsSyntaxError(
                    f"Expected '{{' after method signature '{name}'", line=name_tok.line, col=name_tok.col
                )
            body_close = pairs.get(body_open)
            if body_close is None or body_close >= close_brace_idx:
                raise JsSyntaxError(
                    f"Unclosed method body for '{name}'", line=body_open_tok.line, col=body_open_tok.col
                )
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
            raise JsSyntaxError(f"Invalid modifiers on class field '{name}'", line=name_tok.line, col=name_tok.col)

        init_start = i
        init_end = i
        if after_name is not None and after_name.kind == "punct" and after_name.value == "=":
            i += 1
            init_start = i
            init_end = _consume_js_statement_expr(tokens, pairs, init_start, close_brace_idx)
            i = init_end
        elif (
            after_name is not None
            and not (after_name.kind == "punct" and after_name.value == ";")
            and after_name.line == name_tok.line
            and i < close_brace_idx
        ):
            raise JsSyntaxError(
                f"Unexpected token '{after_name.value}' after class field '{name}'",
                line=after_name.line,
                col=after_name.col,
            )
        semi = _tok_at(tokens, i)
        if semi is not None and semi.kind == "punct" and semi.value == ";":
            i += 1

        if not is_private:
            init_slice = tokens[init_start:init_end]
            if is_static and name in stimulus_statics:
                stimulus_statics[name].append(_format_js_tokens(init_slice))
            else:
                summary_str = _summarize_js_initializer(init_slice, init_start, pairs, is_static)
                members.append(f"{'static ' if is_static else ''}{name}{summary_str}")

    return stimulus_statics, members


def _read_class_declaration(tokens: Sequence[JsToken], pairs: Mapping[int, int], class_idx: int) -> dict[str, Any]:
    class_tok = tokens[class_idx]
    cur = class_idx + 1
    name: str | None = None
    tok = _tok_at(tokens, cur)
    if tok is not None and tok.kind == "ident" and tok.value != "extends":
        name = tok.value
        cur += 1
    brace_idx = cur
    while brace_idx < len(tokens):
        b_tok = tokens[brace_idx]
        if b_tok.kind == "punct" and b_tok.value == "{":
            break
        if b_tok.kind == "punct" and b_tok.value in ("(", "["):
            close = pairs.get(brace_idx)
            if close is None:
                raise JsSyntaxError("Unbalanced class extends expression", line=b_tok.line, col=b_tok.col)
            brace_idx = close + 1
            continue
        brace_idx += 1
    if brace_idx >= len(tokens) or tokens[brace_idx].value != "{":
        raise JsSyntaxError("Missing class body", line=class_tok.line, col=class_tok.col)
    close_brace_idx = pairs.get(brace_idx)
    if close_brace_idx is None:
        raise JsSyntaxError("Unclosed class body", line=tokens[brace_idx].line, col=tokens[brace_idx].col)
    header = _format_js_tokens(tokens[class_idx:brace_idx])
    return {"name": name, "header": header, "open_brace_idx": brace_idx, "close_brace_idx": close_brace_idx}


def _extract_controller_surface_from_tokens(
    tokens: Sequence[JsToken], pairs: Mapping[int, int]
) -> dict[str, list[str]]:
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
        if tok.kind == "ident" and tok.value == "export":
            cur = i + 1
            is_default = False
            cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "default":
                is_default = True
                cur += 1
                cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "class":
                cls = _read_class_declaration(tokens, pairs, cur)
                exported_classes.append(cls)
                i = cls["close_brace_idx"] + 1
                continue
            if (
                is_default
                and cur_tok is not None
                and cur_tok.kind == "ident"
                and cur_tok.value not in ("function", "async")
            ):
                end = _consume_js_statement_expr(tokens, pairs, cur, length)
                if end == cur + 1 and cur_tok.value not in exported_names_seen:
                    exported_names_seen.add(cur_tok.value)
                    exported_names.append(cur_tok.value)
                end_tok = _tok_at(tokens, end)
                i = end + 1 if (end_tok is not None and end_tok.value == ";") else end
                continue
            if not is_default and cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "{":
                close = pairs[cur]
                next_after = _tok_at(tokens, close + 1)
                if not (next_after is not None and next_after.kind == "ident" and next_after.value == "from"):
                    j = cur + 1
                    while j < close:
                        if tokens[j].kind == "ident":
                            if tokens[j].value == "as":
                                j += 2
                                continue
                            if tokens[j].value not in exported_names_seen:
                                exported_names_seen.add(tokens[j].value)
                                exported_names.append(tokens[j].value)
                        j += 1
                i = close + 1
                continue
        if tok.kind == "ident" and tok.value == "class":
            cls = _read_class_declaration(tokens, pairs, i)
            if cls["name"] is not None:
                top_level_classes[cls["name"]] = cls
            i = cls["close_brace_idx"] + 1
            continue
        if tok.kind == "punct" and tok.value in ("{", "(", "["):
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
            t0.kind == "ident"
            and t0.value == "this"
            and t1 is not None
            and t1.kind == "punct"
            and t1.value == "."
            and t2 is not None
            and t2.kind == "ident"
            and t2.value == "dispatch"
            and t3 is not None
            and t3.kind == "punct"
            and t3.value == "("
        ):
            close_paren = pairs[idx + 3]
            arg_end = _find_first_top_level_comma(tokens, pairs, idx + 4, close_paren)
            events.add(f"dispatch:{_format_js_tokens(tokens[idx + 4 : arg_end])}")
        if (
            t0.kind == "ident"
            and t0.value == "new"
            and t1 is not None
            and t1.kind == "ident"
            and t1.value == "CustomEvent"
            and t2 is not None
            and t2.kind == "punct"
            and t2.value == "("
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


def _extract_module_exports_surface_from_tokens(
    tokens: Sequence[JsToken], pairs: Mapping[int, int]
) -> dict[str, list[str]]:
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
        if cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "async":
            is_async = True
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        if cur_tok is None or cur_tok.kind != "ident" or cur_tok.value != "function":
            return None
        fn_tok = cur_tok
        cur += 1
        is_gen = False
        cur_tok = _tok_at(tokens, cur)
        if cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value == "*":
            is_gen = True
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        name: str | None = None
        if cur_tok is not None and cur_tok.kind == "ident":
            name = cur_tok.value
            cur += 1
            cur_tok = _tok_at(tokens, cur)
        if cur_tok is None or cur_tok.kind != "punct" or cur_tok.value != "(":
            raise JsSyntaxError("Expected parameter list in function declaration", line=fn_tok.line, col=fn_tok.col)
        close_paren = pairs[cur]
        body_open = close_paren + 1
        body_open_tok = _tok_at(tokens, body_open)
        if body_open_tok is None or body_open_tok.kind != "punct" or body_open_tok.value != "{":
            raise JsSyntaxError("Expected function body", line=fn_tok.line, col=fn_tok.col)
        body_close = pairs[body_open]
        params = _format_js_tokens(tokens[cur : close_paren + 1])
        sig = f"{'async ' if is_async else ''}function{'*' if is_gen else ''}{f' {name}' if name else ''}{params}"
        return {"name": name, "sig": sig, "end": body_close + 1}

    # First pass: record non-exported top-level classes/functions for indirect `export { Foo }` / `export default Foo`.
    i = 0
    while i < length:
        tok = tokens[i]
        if tok.kind == "ident" and tok.value == "export":
            i += 1
            t = _tok_at(tokens, i)
            if t is not None and t.kind == "ident" and t.value == "default":
                i += 1
                t = _tok_at(tokens, i)
            if t is not None and t.kind == "ident" and t.value == "class":
                cls = _read_class_declaration(tokens, pairs, i)
                i = cls["close_brace_idx"] + 1
                continue
            fn = _read_function_decl(i)
            if fn is not None:
                i = fn["end"]
                continue
            continue
        if tok.kind == "ident" and tok.value == "class":
            cls = _read_class_declaration(tokens, pairs, i)
            if cls["name"] is not None:
                local_classes[cls["name"]] = cls
            i = cls["close_brace_idx"] + 1
            continue
        nxt_tok = _tok_at(tokens, i + 1)
        if (tok.kind == "ident" and tok.value == "function") or (
            tok.kind == "ident"
            and tok.value == "async"
            and nxt_tok is not None
            and nxt_tok.kind == "ident"
            and nxt_tok.value == "function"
        ):
            fn = _read_function_decl(i)
            if fn is not None:
                if fn["name"] is not None:
                    local_functions[fn["name"]] = fn["sig"]
                i = fn["end"]
                continue
        if tok.kind == "punct" and tok.value in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        i += 1

    # Second pass: extract all top-level exports.
    i = 0
    while i < length:
        tok = tokens[i]
        if tok.kind == "ident" and tok.value == "export":
            cur = i + 1
            is_default = False
            cur_tok = _tok_at(tokens, cur)
            if cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "default":
                is_default = True
                cur += 1
                cur_tok = _tok_at(tokens, cur)

            if cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "class":
                cls = _read_class_declaration(tokens, pairs, cur)
                _record_class_export("export default " if is_default else "export ", cls)
                i = cls["close_brace_idx"] + 1
                continue

            cur_next = _tok_at(tokens, cur + 1)
            if (cur_tok is not None and cur_tok.kind == "ident" and cur_tok.value == "function") or (
                cur_tok is not None
                and cur_tok.kind == "ident"
                and cur_tok.value == "async"
                and cur_next is not None
                and cur_next.kind == "ident"
                and cur_next.value == "function"
            ):
                fn = _read_function_decl(cur)
                assert fn is not None
                exports_set.add(f"{'export default ' if is_default else 'export '}{fn['sig']}")
                i = fn["end"]
                continue

            if (
                not is_default
                and cur_tok is not None
                and cur_tok.kind == "ident"
                and cur_tok.value in ("const", "let", "var")
            ):
                decl_kind = cur_tok.value
                cur += 1
                while cur < length:
                    name_start = cur
                    t_cur = _tok_at(tokens, cur)
                    if t_cur is not None and t_cur.kind == "punct" and t_cur.value in ("{", "["):
                        cur = pairs.get(cur, cur) + 1
                    elif t_cur is not None and t_cur.kind == "ident":
                        cur += 1
                    else:
                        bad_val = t_cur.value if t_cur is not None else "EOF"
                        bad_line = t_cur.line if t_cur is not None else tok.line
                        bad_col = t_cur.col if t_cur is not None else tok.col
                        raise JsSyntaxError(
                            f"Unexpected token '{bad_val}' in export {decl_kind}", line=bad_line, col=bad_col
                        )
                    binding = _format_js_tokens(tokens[name_start:cur])
                    summary_str = ""
                    eq_tok = _tok_at(tokens, cur)
                    if eq_tok is not None and eq_tok.kind == "punct" and eq_tok.value == "=":
                        cur += 1
                        init_start = cur
                        init_end = _consume_js_declarator_init(tokens, pairs, init_start, length)
                        summary_str = _summarize_js_initializer(tokens[init_start:init_end], init_start, pairs, False)
                        cur = init_end
                    exports_set.add(f"export {decl_kind} {binding}{summary_str}")
                    sep_tok = _tok_at(tokens, cur)
                    if sep_tok is not None and sep_tok.kind == "punct" and sep_tok.value == ",":
                        cur += 1
                        continue
                    if sep_tok is not None and sep_tok.kind == "punct" and sep_tok.value == ";":
                        cur += 1
                    break
                i = cur
                continue

            if not is_default and cur_tok is not None and cur_tok.kind == "punct" and cur_tok.value in ("{", "*"):
                clause_start = cur
                is_brace_export = cur_tok.value == "{"
                close_brace = pairs[cur] if is_brace_export else -1
                end = _consume_js_statement_expr(tokens, pairs, cur, length)
                exports_set.add(f"export {_format_js_tokens(tokens[clause_start:end])}")
                after_brace = _tok_at(tokens, close_brace + 1) if is_brace_export else None
                if is_brace_export and not (
                    after_brace is not None and after_brace.kind == "ident" and after_brace.value == "from"
                ):
                    j = clause_start + 1
                    while j < close_brace:
                        if tokens[j].kind == "ident":
                            if tokens[j].value == "as":
                                j += 2
                                continue
                            local_name = tokens[j].value
                            if local_name in local_classes:
                                _record_class_export("export ", local_classes[local_name])
                            elif local_name in local_functions:
                                exports_set.add(f"export {local_functions[local_name]}")
                        j += 1
                end_tok = _tok_at(tokens, end)
                i = end + 1 if (end_tok is not None and end_tok.value == ";") else end
                continue

            if is_default:
                expr_end = _consume_js_statement_expr(tokens, pairs, cur, length)
                expr_slice = tokens[cur:expr_end]
                if len(expr_slice) == 1 and expr_slice[0].kind == "ident":
                    local_name = expr_slice[0].value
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
                i = expr_end + 1 if (end_tok is not None and end_tok.value == ";") else expr_end
                continue

        if tok.kind == "punct" and tok.value in ("{", "(", "["):
            i = pairs.get(i, i) + 1
            continue
        i += 1

    return {"exports": sorted(exports_set)}


def extract_controller_surface(source: str) -> dict[str, list[str]]:
    """Extract the public documented surface of a Stimulus controller (``assets/controllers/*.js``)."""
    if not source.strip():
        return {"values": [], "targets": [], "outlets": [], "classes": [], "events": [], "actions": []}
    tokens, pairs = lex_js(source)
    return _extract_controller_surface_from_tokens(tokens, pairs)


def extract_module_exports_surface(source: str) -> dict[str, list[str]]:
    """Extract exported declarations and exported class public members of a JS module (``assets/lib/*.js``)."""
    if not source.strip():
        return {"exports": []}
    tokens, pairs = lex_js(source)
    return _extract_module_exports_surface_from_tokens(tokens, pairs)


def extract_js_surface(source: str) -> dict[str, list[str]]:
    """Extract the combined Stimulus controller and module export public surface of a JS file."""
    if not source.strip():
        return {
            "values": [],
            "targets": [],
            "outlets": [],
            "classes": [],
            "events": [],
            "actions": [],
            "exports": [],
        }
    tokens, pairs = lex_js(source)
    controller = _extract_controller_surface_from_tokens(tokens, pairs)
    exports = _extract_module_exports_surface_from_tokens(tokens, pairs)
    return {**controller, **exports}
