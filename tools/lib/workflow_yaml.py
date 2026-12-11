"""Fail-closed pure-Python stdlib YAML 1.2 AST parser and traversal helpers for workflows.

Parses GitHub Actions workflow YAML using only the Python 3.12 standard library (zero
third-party packages; runs cleanly under ``python3 -I -S -B``). Every scalar stays an exact
string (no YAML 1.1 ``on``/``off`` boolean coercion), every AST node retains its 1-based
source line number and raw normalized source span, and unrecognized or hostile YAML
constructs fail closed.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
import re

MAX_AST_NODES = 20_000
MAX_AST_VISITS = 20_000
MAX_AST_DEPTH = 64
MAX_DECODED_BYTES = 2 * 1024 * 1024

_MERGE_TAG = "tag:yaml.org,2002:merge"
_DISALLOWED_CHAR_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x84\x86-\x9f\ud800-\udfff\ufffe\uffff]")
_HEX_RE = re.compile(r"^[0-9A-Fa-f]+\Z")
_PROP_SCAN_RE = re.compile(r"(?:&[^\s,\[\]{}]+|!(?:<[^>\s]+>|!?[^\s,\[\]{}]*))[ \t]*")
_SQ_LINE_RE = re.compile(r"'(?:''|[^'\n])*'")
_DQ_LINE_RE = re.compile(r'"(?:\\[^\n]|[^"\\\n])*"')
_DQ_CHUNK_RE = re.compile(r'[^"\\\n]+')
_SQ_CHUNK_RE = re.compile(r"[^'\n]+")
_PLAIN_CHUNK_RE = re.compile(r"[^:\n#,\[\]{} \t]+")
_FLOW_IND = frozenset(",[]{}")
_PROP_STOP = frozenset(" \t\n,[]{}")
_PLAIN_BAD_START = frozenset(",[]{}#&*!|>'\"%@`")

_SIMPLE_ESCAPES: dict[str, str] = {
    "0": "\x00", "a": "\x07", "b": "\x08", "t": "\t", "\t": "\t", "n": "\n",
    "v": "\x0b", "f": "\x0c", "r": "\r", "e": "\x1b", " ": " ", '"': '"',
    "/": "/", "\\": "\\", "N": "\u0085", "_": "\u00a0", "L": "\u2028", "P": "\u2029",
}


@dataclass(eq=False)
class YamlNode:
    line: int
    start: int
    end: int
    explicit_tag: str | None = None
    anchor: str | None = None


@dataclass(eq=False)
class ScalarNode(YamlNode):
    value: str = ""
    style: str | None = None


@dataclass(eq=False)
class SequenceNode(YamlNode):
    value: list[YamlNode] = field(default_factory=list)
    flow_style: bool = False


@dataclass(eq=False)
class MappingNode(YamlNode):
    value: list[tuple[YamlNode, YamlNode]] = field(default_factory=list)
    flow_style: bool = False


@dataclass
class WorkflowDocument:
    """Parsed workflow YAML AST plus fail-closed structural diagnostics."""

    source: str
    root: MappingNode | None
    problems: list[str]
    fatal: bool
    explicit_tags: dict[int, str]
    anchors: dict[int, str]
    alias_references: list[tuple[int, str]]

    def has_explicit_tag(self, node: YamlNode) -> bool:
        return id(node) in self.explicit_tags

    def explicit_tag(self, node: YamlNode) -> str | None:
        return self.explicit_tags.get(id(node))

    def raw_slice(self, node: YamlNode) -> str:
        return self.source[node.start : node.end]

    def has_escaped_double_quotes(self, node: ScalarNode) -> bool:
        return node.style == '"' and "\\" in self.source[node.start : node.end]


def node_line(node: YamlNode) -> int:
    return node.line


def scalar_expr_line(node: ScalarNode, char_offset: int) -> int:
    base = node.line + (1 if node.style in ("|", ">") else 0)
    return base + node.value[:char_offset].count("\n")


class _YamlParseError(Exception):
    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.message, self.line = message, line


class _YamlPolicyFatalError(Exception):
    def __init__(self, rendered_problem: str) -> None:
        super().__init__(rendered_problem)
        self.rendered_problem = rendered_problem


class _Parser:
    """Strict-subset YAML 1.2 recursive-descent parser for GitHub Actions workflows."""

    def __init__(
        self, src: str, *, file: str, allow_aliases: bool, max_nodes: int, max_depth: int, max_decoded_bytes: int
    ) -> None:
        self.src, self.n = src, len(src)
        self.pos = self.line_start = self.node_count = self.depth = self.decoded_bytes = 0
        self.line = 1
        self.file, self.allow_aliases = file, allow_aliases
        self.max_nodes, self.max_depth, self.max_decoded_bytes = max_nodes, max_depth, max_decoded_bytes
        self.anchors: dict[str, YamlNode] = {}
        self.node_anchors: dict[int, str] = {}
        self.explicit_tags: dict[int, str] = {}
        self.alias_references: list[tuple[int, str]] = []

    @property
    def col(self) -> int:
        return self.pos - self.line_start

    def _ch(self) -> str:
        return self.src[self.pos] if self.pos < self.n else ""

    def _err(self, msg: str, line: int | None = None) -> None:
        raise _YamlParseError(msg, self.line if line is None else line)

    def _go(self, new_pos: int) -> None:
        chunk = self.src[self.pos : new_pos]
        nl = chunk.count("\n")
        if nl:
            self.line += nl
            self.line_start = new_pos - (len(chunk) - chunk.rfind("\n") - 1)
        self.pos = new_pos

    def _enter(self) -> None:
        self.node_count += 1
        if self.node_count > self.max_nodes:
            self._err(f"YAML document exceeds node limit ({self.max_nodes})")
        self.depth += 1
        if self.depth > self.max_depth:
            self._err(f"YAML nesting exceeds depth limit ({self.max_depth})")

    def _charge(self, value: str, line: int) -> None:
        self.decoded_bytes += len(value.encode("utf-8"))
        if self.decoded_bytes > self.max_decoded_bytes:
            raise _YamlPolicyFatalError(
                f"{self.file}:{line}: YAML decoded text exceeds safety budget ({self.max_decoded_bytes} bytes)"
            )

    def _reg(self, node: YamlNode, anchor: str | None, tag: str | None) -> YamlNode:
        node.anchor, node.explicit_tag = anchor, tag
        if tag is not None:
            self.explicit_tags[id(node)] = tag
        if anchor is not None:
            if anchor in self.anchors:
                self._err(f"found duplicate anchor '{anchor}'", node.line)
            self.anchors[anchor] = node
            self.node_anchors[id(node)] = anchor
        return node

    def _empty(self, line: int, offset: int, anchor: str | None = None, tag: str | None = None) -> ScalarNode:
        self._enter()
        try:
            node = ScalarNode(line=line, start=offset, end=offset, value="", style=None)
            self._reg(node, anchor, tag)
            return node
        finally:
            self.depth -= 1

    def _ws(self) -> None:
        while self.pos < self.n and self.src[self.pos] in (" ", "\t"):
            self.pos += 1

    def _sep(self, pos: int, *, in_flow: bool = False) -> bool:
        return pos >= self.n or self.src[pos] in (" ", "\t", "\n") or (in_flow and self.src[pos] in _FLOW_IND)

    def _marker(self, pos: int, marker: str | None = None) -> bool:
        if pos != 0 and self.src[pos - 1] != "\n":
            return False
        return any(self.src.startswith(m, pos) and self._sep(pos + 3) for m in ((marker,) if marker else ("---", "...")))

    def _at_end(self) -> bool:
        return self.pos >= self.n or self._marker(self.pos)

    def _is_seq(self) -> bool:
        return self._ch() == "-" and self._sep(self.pos + 1)

    def _skip_block(self) -> None:
        while self.pos < self.n:
            self._ws()
            ch = self._ch()
            if not ch:
                return
            if ch == "#":
                eol = self.src.find("\n", self.pos)
                self.pos = self.n if eol == -1 else eol
            if self._ch() == "\n":
                self._go(self.pos + 1)
                continue
            if self.pos < self.n and "\t" in self.src[self.line_start : self.pos]:
                self._err("tab character cannot be used for indentation")
            return

    def _skip_flow(self) -> None:
        while self.pos < self.n:
            ch = self.src[self.pos]
            if ch in (" ", "\t", "\n"):
                self._go(self.pos + 1)
            elif ch == "#" and (self.pos == 0 or self.src[self.pos - 1] in (" ", "\t", "\n")):
                eol = self.src.find("\n", self.pos)
                self.pos = self.n if eol == -1 else eol
            elif self._marker(self.pos):
                self._err("unexpected document marker inside flow collection")
            else:
                return

    def _eol_skip_block(self) -> None:
        if self._ch() == "#":
            eol = self.src.find("\n", self.pos)
            self.pos = self.n if eol == -1 else eol
        if self._ch() == "\n":
            self._go(self.pos + 1)
        self._skip_block()

    def _expect_eol(self) -> None:
        ws_start = self.pos
        self._ws()
        ch = self._ch()
        if not ch:
            return
        if ch == "\n":
            self._go(self.pos + 1)
            return
        if ch == "#" and (self.pos > ws_start or self.pos == self.line_start):
            eol = self.src.find("\n", self.pos)
            self._go(self.n if eol == -1 else eol + 1)
            return
        if ch == ":" and self._sep(self.pos + 1):
            self._err("mapping values are not allowed in this context")
        self._err(f"unexpected character {ch!r} after YAML node")

    def _parse_props(
        self, *, anchor: str | None = None, tag: str | None = None, in_flow: bool = False
    ) -> tuple[str | None, str | None, bool]:
        found = False
        while self._ch() in ("&", "!"):
            if self.src[self.pos] == "&":
                if anchor is not None:
                    self._err("duplicate anchor property on YAML node")
                p = self.pos + 1
                while p < self.n and self.src[p] not in _PROP_STOP:
                    p += 1
                if p == self.pos + 1:
                    self._err("expected anchor name after '&'")
                anchor, self.pos = self.src[self.pos + 1 : p], p
            else:
                if tag is not None:
                    self._err("duplicate tag property on YAML node")
                p = self.pos + 1
                if p < self.n and self.src[p] == "<":
                    q = p + 1
                    while q < self.n and self.src[q] not in (">", " ", "\t", "\n"):
                        q += 1
                    if q >= self.n or self.src[q] != ">" or q == p + 1:
                        self._err("invalid verbatim YAML tag")
                    tag, self.pos = self.src[p + 1 : q], q + 1
                else:
                    sec = p < self.n and self.src[p] == "!"
                    s = q = p + (1 if sec else 0)
                    while q < self.n and self.src[q] not in _PROP_STOP:
                        q += 1
                    suf = self.src[s:q]
                    if (sec and not suf) or "!" in suf:
                        self._err(f"unsupported YAML tag '{self.src[self.pos:q]}'")
                    tag, self.pos = (f"tag:yaml.org,2002:{suf}" if sec else "!" + suf), q
            found = True
            self._skip_flow() if in_flow else self._ws()
        return anchor, tag, found

    def _is_key_ahead(self) -> bool:
        p, n = self.pos, self.n
        for _ in range(2):
            m = _PROP_SCAN_RE.match(self.src, p)
            if m is None:
                break
            p = m.end()
        if p >= n or self.src[p] in "\n#|>%@`,]}":
            return False
        ch = self.src[p]
        if ch in ("-", "?", ":") and self._sep(p + 1):
            return False
        json_like = False
        if ch in ("'", '"'):
            m = (_SQ_LINE_RE if ch == "'" else _DQ_LINE_RE).match(self.src, p)
            if m is None:
                return False
            p, json_like = m.end(), True
        elif ch in ("[", "{"):
            depth, json_like = 0, True
            while p < n and self.src[p] != "\n":
                c = self.src[p]
                if c in ("'", '"'):
                    m = (_SQ_LINE_RE if c == "'" else _DQ_LINE_RE).match(self.src, p)
                    if m is None:
                        return False
                    p = m.end()
                    continue
                depth += 1 if c in ("[", "{") else (-1 if c in ("]", "}") else 0)
                p += 1
                if depth == 0:
                    break
            else:
                return False
        elif ch == "*":
            s = p = p + 1
            while p < n and self.src[p] not in _PROP_STOP:
                p += 1
            if p == s:
                return False
        else:
            s = p
            while p < n and self.src[p] != "\n":
                if self.src[p] == ":" and self._sep(p + 1):
                    return True
                if self.src[p] == "#" and p > s and self.src[p - 1] in (" ", "\t"):
                    return False
                p += 1
            return False
        while p < n and self.src[p] in (" ", "\t"):
            p += 1
        return p < n and self.src[p] == ":" and (json_like or self._sep(p + 1))

    def _parse_alias(self, anchor: str | None, tag: str | None) -> YamlNode:
        line = self.line
        if anchor is not None or tag is not None:
            self._err("YAML alias cannot carry an anchor or tag property", line)
        p = self.pos + 1
        while p < self.n and self.src[p] not in _PROP_STOP:
            p += 1
        if p == self.pos + 1:
            self._err("expected alias name after '*'", line)
        name, self.pos = self.src[self.pos + 1 : p], p
        self.alias_references.append((line, name))
        if name not in self.anchors:
            self._err(f"found undefined alias '{name}'", line)
        if not self.allow_aliases:
            raise _YamlPolicyFatalError(f"{self.file}:{line}: YAML alias '*{name}' is not allowed in workflow YAML")
        self._enter()
        self.depth -= 1
        return self.anchors[name]

    def _parse_quoted(
        self, quote: str, *, parent_indent: int, in_flow: bool, anchor: str | None, tag: str | None
    ) -> ScalarNode:
        self._enter()
        try:
            start, start_line = self.pos, self.line
            self.pos += 1
            chars: list[str] = []
            keep_end = 0
            while self.pos < self.n:
                ch = self.src[self.pos]
                if ch == quote:
                    if quote == "'" and self.pos + 1 < self.n and self.src[self.pos + 1] == "'":
                        self.pos += 2
                        chars.append("'")
                        keep_end = len(chars)
                        continue
                    self.pos += 1
                    value = "".join(chars)
                    self._charge(value, start_line)
                    node = ScalarNode(line=start_line, start=start, end=self.pos, value=value, style=quote)
                    self._reg(node, anchor, tag)
                    return node
                if quote == '"' and ch == "\\":
                    self.pos += 1
                    esc = self._ch()
                    if not esc:
                        self._err("unterminated escape sequence in double-quoted scalar", start_line)
                    if esc == "\n":
                        self._go(self.pos + 1)
                        while self.pos < self.n:
                            if self._marker(self.pos):
                                self._err("unexpected document marker inside double-quoted scalar")
                            self._ws()
                            if self._ch() == "\n":
                                self._go(self.pos + 1)
                                chars.append("\n")
                                continue
                            break
                    elif esc in _SIMPLE_ESCAPES:
                        self.pos += 1
                        chars.append(_SIMPLE_ESCAPES[esc])
                    elif esc in ("x", "u", "U"):
                        width = 2 if esc == "x" else (4 if esc == "u" else 8)
                        hx = self.src[self.pos + 1 : self.pos + 1 + width]
                        if len(hx) != width or _HEX_RE.match(hx) is None:
                            self._err(f"invalid \\{esc} escape sequence in double-quoted scalar")
                        code = int(hx, 16)
                        if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                            self._err(f"invalid Unicode code point in \\{esc} escape sequence")
                        self.pos += 1 + width
                        chars.append(chr(code))
                    else:
                        self._err(f"unsupported escape sequence '\\{esc}' in double-quoted scalar")
                    keep_end = len(chars)
                elif ch == "\n":
                    while len(chars) > keep_end:
                        trimmed = chars[-1].rstrip(" \t")
                        if trimmed:
                            chars[-1] = trimmed
                            break
                        chars.pop()
                    newlines = 0
                    while self._ch() == "\n":
                        self._go(self.pos + 1)
                        newlines += 1
                        if self._marker(self.pos):
                            self._err("unexpected document marker inside quoted scalar")
                        ws_start = self.pos
                        self._ws()
                        if self._ch() not in ("", "\n"):
                            if not in_flow and parent_indent >= 0:
                                if "\t" in self.src[ws_start : self.pos]:
                                    self._err("tab character cannot be used for indentation")
                                if self.col <= parent_indent:
                                    self._err("quoted scalar continuation line is not indented past parent")
                            break
                    chars.append(" " if newlines == 1 else "\n" * (newlines - 1))
                    keep_end = len(chars)
                else:
                    m = (_DQ_CHUNK_RE if quote == '"' else _SQ_CHUNK_RE).match(self.src, self.pos)
                    assert m is not None
                    chars.append(m.group(0))
                    self.pos = m.end()
            self._err(f"unterminated {'double' if quote == '\"' else 'single'}-quoted scalar", start_line)
            raise AssertionError("unreachable")
        finally:
            self.depth -= 1

    def _raw_line(self, pos: int) -> tuple[int, bool, int, bool]:
        eol = self.src.find("\n", pos)
        had_nl = eol != -1
        end = eol if had_nl else self.n
        sp = 0
        while pos + sp < end and self.src[pos + sp] == " ":
            sp += 1
        return end, had_nl, sp, pos + sp == end

    def _parse_block_scalar(self, *, parent_indent: int, anchor: str | None, tag: str | None) -> ScalarNode:
        self._enter()
        try:
            style, start, start_line = self.src[self.pos], self.pos, self.line
            self.pos += 1
            chomp, explicit_indent = "", None
            while self._ch() not in ("", " ", "\t", "\n"):
                c = self.src[self.pos]
                if c in ("-", "+") and not chomp:
                    chomp = c
                elif "1" <= c <= "9" and explicit_indent is None:
                    explicit_indent = int(c)
                else:
                    self._err(f"invalid block scalar header character {c!r}", start_line)
                self.pos += 1
            self._expect_eol()

            block_indent: int | None = max(parent_indent, 0) + explicit_indent if explicit_indent is not None else None
            if block_indent is None:
                p, max_empty = self.pos, 0
                while p < self.n and not self._marker(p):
                    end, had_nl, sp, all_sp = self._raw_line(p)
                    if all_sp:
                        max_empty = max(max_empty, sp)
                        p = end + (1 if had_nl else 0)
                        continue
                    if sp > parent_indent:
                        if max_empty > sp:
                            self._err("leading all-space line in block scalar is indented past first content line")
                        block_indent = sp
                    break

            content: list[str] = []
            pending_empty, last_nl = 0, False
            while not self._at_end():
                end, had_nl, sp, all_sp = self._raw_line(self.pos)
                if all_sp:
                    self._go(end + (1 if had_nl else 0))
                    if block_indent is not None and sp > block_indent:
                        content.extend("" for _ in range(pending_empty))
                        pending_empty = 0
                        content.append(" " * (sp - block_indent))
                        last_nl = had_nl
                    elif had_nl:
                        pending_empty += 1
                    continue
                if block_indent is None or sp < block_indent:
                    break
                content.extend("" for _ in range(pending_empty))
                pending_empty = 0
                content.append(self.src[self.pos + block_indent : end])
                last_nl = had_nl
                self._go(end + (1 if had_nl else 0))

            if not content:
                value = ("\n" * pending_empty) if chomp == "+" else ""
            else:
                body = "\n".join(content) if style == "|" else _fold_block_lines(content)
                tail = "\n" if last_nl else ""
                value = body if chomp == "-" else (body + tail + ("\n" * pending_empty if chomp == "+" else ""))

            self._charge(value, start_line)
            node = ScalarNode(line=start_line, start=start, end=self.pos, value=value, style=style)
            self._reg(node, anchor, tag)
            return node
        finally:
            self.depth -= 1

    def _parse_plain(
        self, *, parent_indent: int, in_flow: bool, single_line: bool, anchor: str | None, tag: str | None
    ) -> ScalarNode:
        self._enter()
        try:
            start, start_line = self.pos, self.line
            ch = self.src[self.pos]
            if ch in _PLAIN_BAD_START or (ch in ("-", "?", ":") and self._sep(self.pos + 1, in_flow=in_flow)):
                self._err(f"character {ch!r} cannot start a plain YAML scalar")
            segments: list[str] = []
            while True:
                p = seg_start = last_non_ws = self.pos
                hit_comment = False
                while p < self.n and self.src[p] != "\n":
                    m = _PLAIN_CHUNK_RE.match(self.src, p)
                    if m is not None:
                        p = last_non_ws = m.end()
                        continue
                    c = self.src[p]
                    if (in_flow and c in _FLOW_IND) or (c == ":" and self._sep(p + 1, in_flow=in_flow)):
                        break
                    if c == "#" and p > seg_start and self.src[p - 1] in (" ", "\t"):
                        hit_comment = True
                        break
                    p += 1
                    if c not in (" ", "\t"):
                        last_non_ws = p
                segments.append(self.src[seg_start:last_non_ws])
                self.pos = last_non_ws
                if single_line or hit_comment or self.pos >= self.n:
                    break
                saved = (self.pos, self.line, self.line_start)
                self._ws()
                if self._ch() != "\n":
                    self.pos, self.line, self.line_start = saved
                    break
                newlines, cont = 0, False
                while self._ch() == "\n":
                    self._go(self.pos + 1)
                    newlines += 1
                    if self._marker(self.pos):
                        break
                    ws_start = self.pos
                    self._ws()
                    nxt = self._ch()
                    if nxt in ("", "#"):
                        break
                    if nxt == "\n":
                        continue
                    if not in_flow:
                        if "\t" in self.src[ws_start : self.pos]:
                            self._err("tab character cannot be used for indentation")
                        if self.col <= parent_indent:
                            break
                    elif nxt in _FLOW_IND or (nxt == ":" and self._sep(self.pos + 1, in_flow=True)):
                        break
                    cont = True
                    break
                if not cont:
                    self.pos, self.line, self.line_start = saved
                    break
                segments.append(" " if newlines == 1 else "\n" * (newlines - 1))
            value = "".join(segments)
            self._charge(value, start_line)
            node = ScalarNode(line=start_line, start=start, end=self.pos, value=value, style=None)
            self._reg(node, anchor, tag)
            return node
        finally:
            self.depth -= 1

    def _parse_atom(
        self, *, parent_indent: int, in_flow: bool, single_line: bool, anchor: str | None, tag: str | None
    ) -> tuple[YamlNode, bool]:
        ch = self.src[self.pos]
        if ch == "*":
            return self._parse_alias(anchor, tag), False
        if ch == "[":
            return self._parse_flow_seq(anchor, tag), True
        if ch == "{":
            return self._parse_flow_map(anchor, tag), True
        if ch in ('"', "'"):
            return self._parse_quoted(ch, parent_indent=parent_indent, in_flow=in_flow, anchor=anchor, tag=tag), True
        return (
            self._parse_plain(
                parent_indent=parent_indent, in_flow=in_flow, single_line=single_line, anchor=anchor, tag=tag
            ),
            False,
        )

    def _parse_flow_seq(self, anchor: str | None, tag: str | None) -> SequenceNode:
        self._enter()
        try:
            start, start_line = self.pos, self.line
            self.pos += 1
            node = SequenceNode(line=start_line, start=start, end=start, flow_style=True)
            self._reg(node, anchor, tag)
            while True:
                self._skip_flow()
                if self.pos >= self.n:
                    self._err("unterminated flow sequence '['", start_line)
                if self._ch() == "]":
                    self.pos += 1
                    node.end = self.pos
                    return node
                item = self._parse_flow_node()
                self._skip_flow()
                if self._ch() == ":":
                    self._enter()
                    try:
                        self.pos += 1
                        self._skip_flow()
                        val = self._empty(self.line, self.pos) if self._ch() in (",", "]") else self._parse_flow_node()
                        item = MappingNode(line=item.line, start=item.start, end=val.end, value=[(item, val)], flow_style=True)
                    finally:
                        self.depth -= 1
                    self._skip_flow()
                node.value.append(item)
                if self._ch() == ",":
                    self.pos += 1
                    continue
                if self._ch() == "]":
                    self.pos += 1
                    node.end = self.pos
                    return node
                self._err("expected ',' or ']' in flow sequence")
        finally:
            self.depth -= 1

    def _parse_flow_map(self, anchor: str | None, tag: str | None) -> MappingNode:
        self._enter()
        try:
            start, start_line = self.pos, self.line
            self.pos += 1
            node = MappingNode(line=start_line, start=start, end=start, flow_style=True)
            self._reg(node, anchor, tag)
            while True:
                self._skip_flow()
                if self.pos >= self.n:
                    self._err("unterminated flow mapping '{'", start_line)
                if self._ch() == "}":
                    self.pos += 1
                    node.end = self.pos
                    return node
                if self._ch() == "?" and self._sep(self.pos + 1, in_flow=True):
                    self._err("explicit complex YAML mapping keys '?' are not supported")
                key_node = self._empty(self.line, self.pos) if self._ch() == ":" else self._parse_flow_node()
                self._skip_flow()
                if self._ch() == ":":
                    self.pos += 1
                    self._skip_flow()
                    val_node = self._empty(self.line, self.pos) if self._ch() in (",", "}") else self._parse_flow_node()
                elif self._ch() in (",", "}"):
                    val_node = self._empty(self.line, self.pos)
                else:
                    self._err("expected ':', ',' or '}' in flow mapping")
                node.value.append((key_node, val_node))
                self._skip_flow()
                if self._ch() == ",":
                    self.pos += 1
                    continue
                if self._ch() == "}":
                    self.pos += 1
                    node.end = self.pos
                    return node
                self._err("expected ',' or '}' in flow mapping")
        finally:
            self.depth -= 1

    def _parse_flow_node(self) -> YamlNode:
        self._skip_flow()
        if self.pos >= self.n:
            self._err("unexpected end of input in flow collection")
        anchor, tag, _ = self._parse_props(in_flow=True)
        ch = self._ch()
        if not ch:
            self._err("unexpected end of input after YAML property in flow collection")
        if ch in (",", "]", "}"):
            if anchor is not None or tag is not None:
                return self._empty(self.line, self.pos, anchor, tag)
            self._err(f"unexpected flow indicator {ch!r}")
        return self._parse_atom(parent_indent=-1, in_flow=True, single_line=False, anchor=anchor, tag=tag)[0]

    def _parse_inline(self, *, parent_indent: int, anchor: str | None, tag: str | None) -> YamlNode:
        if self._ch() in ("|", ">"):
            return self._parse_block_scalar(parent_indent=parent_indent, anchor=anchor, tag=tag)
        node = self._parse_atom(parent_indent=parent_indent, in_flow=False, single_line=False, anchor=anchor, tag=tag)[0]
        self._expect_eol()
        return node

    def _parse_nested_or_empty(
        self, parent_indent: int, line: int, offset: int, anchor: str | None, tag: str | None, *, allow_eq_seq: bool = False
    ) -> YamlNode:
        self._eol_skip_block()
        if self._at_end():
            return self._empty(line, offset, anchor, tag)
        if allow_eq_seq and self.col == parent_indent and self._is_seq():
            return self._parse_block_seq(self.col, anchor=anchor, tag=tag)
        if self.col > parent_indent:
            return self._parse_block_node(parent_indent, anchor=anchor, tag=tag)
        return self._empty(line, offset, anchor, tag)

    def _parse_block_map(self, indent: int, *, anchor: str | None = None, tag: str | None = None) -> MappingNode:
        self._enter()
        try:
            node = MappingNode(line=self.line, start=self.pos, end=self.pos, flow_style=False)
            self._reg(node, anchor, tag)
            first = True
            while True:
                if not first:
                    self._skip_block()
                    if self._at_end() or self.col < indent:
                        break
                    if self.col > indent:
                        self._err("unexpected indentation in block mapping")
                first = False
                if self._ch() == "?" and self._sep(self.pos + 1):
                    self._err("explicit complex YAML mapping keys '?' are not supported")
                ka, kt, _ = self._parse_props()
                if self._ch() in ("", "\n", "#"):
                    self._err("expected YAML mapping key")
                key_node, json_like = self._parse_atom(parent_indent=-1, in_flow=False, single_line=True, anchor=ka, tag=kt)
                self._ws()
                if self._ch() != ":":
                    self._err("expected ':' after YAML mapping key")
                if not json_like and not self._sep(self.pos + 1):
                    self._err("expected whitespace or newline after ':'")
                colon_line = self.line
                self.pos += 1
                after_colon = self.pos
                self._ws()
                va, vt, _ = self._parse_props()
                if self._ch() in ("", "\n", "#"):
                    val_node = self._parse_nested_or_empty(indent, colon_line, after_colon, va, vt, allow_eq_seq=True)
                else:
                    val_node = self._parse_inline(parent_indent=indent, anchor=va, tag=vt)
                node.value.append((key_node, val_node))
                node.end = val_node.end
            return node
        finally:
            self.depth -= 1

    def _parse_block_seq(self, indent: int, *, anchor: str | None = None, tag: str | None = None) -> SequenceNode:
        self._enter()
        try:
            node = SequenceNode(line=self.line, start=self.pos, end=self.pos, flow_style=False)
            self._reg(node, anchor, tag)
            first = True
            while True:
                if not first:
                    self._skip_block()
                    if self._at_end() or self.col < indent:
                        break
                    if self.col > indent:
                        self._err("unexpected indentation in block sequence")
                    if not self._is_seq():
                        break
                first = False
                dash_line = self.line
                self.pos += 1
                after_dash = self.pos
                self._ws()
                if self._ch() in ("", "\n", "#"):
                    item = self._parse_nested_or_empty(indent, dash_line, after_dash, None, None)
                elif self._is_seq() or self._is_key_ahead():
                    if "\t" in self.src[after_dash : self.pos]:
                        self._err("tab character cannot precede a compact block collection")
                    item = self._parse_block_seq(self.col) if self._is_seq() else self._parse_block_map(self.col)
                else:
                    ia, it, _ = self._parse_props()
                    if self._ch() in ("", "\n", "#"):
                        item = self._parse_nested_or_empty(indent, dash_line, after_dash, ia, it)
                    else:
                        item = self._parse_inline(parent_indent=indent, anchor=ia, tag=it)
                node.value.append(item)
                node.end = item.end
            return node
        finally:
            self.depth -= 1

    def _parse_block_node(self, parent_indent: int, *, anchor: str | None = None, tag: str | None = None) -> YamlNode:
        if self._is_seq():
            return self._parse_block_seq(self.col, anchor=anchor, tag=tag)
        if self._ch() == "?" and self._sep(self.pos + 1):
            self._err("explicit complex YAML mapping keys '?' are not supported")
        if self._is_key_ahead():
            return self._parse_block_map(self.col, anchor=anchor, tag=tag)
        anchor, tag, found = self._parse_props(anchor=anchor, tag=tag)
        if found and self._ch() in ("", "\n", "#"):
            return self._parse_nested_or_empty(parent_indent, self.line, self.pos, anchor, tag)
        return self._parse_inline(parent_indent=parent_indent, anchor=anchor, tag=tag)

    def parse_document(self) -> YamlNode | None:
        bad = _DISALLOWED_CHAR_RE.search(self.src)
        if bad is not None:
            self._err(f"disallowed control character U+{ord(bad.group(0)):04X}", self.src[: bad.start()].count("\n") + 1)
        self._skip_block()
        if self.pos >= self.n:
            return None
        if self._ch() == "%":
            self._err("YAML directives are not supported")
        inline_root = False
        if self._marker(self.pos, "---"):
            self.pos += 3
            self._ws()
            if self._ch() in ("", "\n", "#"):
                self._eol_skip_block()
            else:
                inline_root = True
        if self.pos >= self.n:
            return None
        if not inline_root and self._marker(self.pos, "---"):
            self._err("multi-document YAML streams are not supported")
        root = None if (not inline_root and self._marker(self.pos, "...")) else self._parse_block_node(-1)
        self._skip_block()
        if self._marker(self.pos, "..."):
            self.pos += 3
            self._expect_eol()
            self._skip_block()
        if self.pos < self.n:
            self._err(
                "multi-document YAML streams are not supported"
                if self._marker(self.pos, "---")
                else "unexpected trailing content after YAML document"
            )
        return root


def _fold_block_lines(content: list[str]) -> str:
    out: list[str] = []
    i, count = 0, len(content)
    while i < count and content[i] == "":
        out.append("\n")
        i += 1
    prev_indented, first = False, True
    while i < count:
        empty_run = 0
        while i < count and content[i] == "":
            empty_run += 1
            i += 1
        if i >= count:
            break
        cur = content[i]
        cur_indented = cur[0] in (" ", "\t")
        if not first:
            out.append("\n" * (empty_run + 1) if (prev_indented or cur_indented) else (" " if empty_run == 0 else "\n" * empty_run))
        out.append(cur)
        prev_indented, first = cur_indented, False
        i += 1
    return "".join(out)


def parse_workflow_yaml(
    source: str,
    *,
    file: str = "<workflow>",
    allow_aliases: bool = False,
    reject_escaped_double_quotes: bool = True,
    max_nodes: int = MAX_AST_NODES,
    max_visits: int = MAX_AST_VISITS,
    max_depth: int = MAX_AST_DEPTH,
    max_decoded_bytes: int = MAX_DECODED_BYTES,
) -> WorkflowDocument:
    """Parse ``source`` into a fail-closed YAML 1.2 AST and run structural integrity checks."""
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.startswith("\ufeff"):
        normalized = normalized[1:]

    parser = _Parser(
        normalized,
        file=file,
        allow_aliases=allow_aliases,
        max_nodes=max_nodes,
        max_depth=max_depth,
        max_decoded_bytes=max_decoded_bytes,
    )

    def _doc(root: MappingNode | None, probs: list[str], fatal: bool) -> WorkflowDocument:
        return WorkflowDocument(
            source=normalized, root=root, problems=probs, fatal=fatal,
            explicit_tags=parser.explicit_tags, anchors=parser.node_anchors, alias_references=parser.alias_references,
        )

    try:
        root = parser.parse_document()
    except _YamlPolicyFatalError as exc:
        return _doc(None, [exc.rendered_problem], True)
    except _YamlParseError as exc:
        prefix = f"{file}:{exc.line}" if exc.line is not None else file
        return _doc(None, [f"{prefix}: invalid workflow YAML: {exc.message}"], True)
    except RecursionError:
        return _doc(None, [f"{file}: invalid workflow YAML: nesting depth exceeds parser limit"], True)

    if root is None or not isinstance(root, MappingNode):
        return _doc(None, [f"{file}: workflow document must be a YAML mapping"], True)

    problems: list[str] = []
    visits = expanded_bytes = 0
    byte_lengths: dict[int, int] = {}
    active: set[int] = set()
    checked: set[int] = set()

    def _validate(node: YamlNode) -> bool:
        nonlocal visits, expanded_bytes
        nid = id(node)
        if nid in active:
            problems.append(f"{file}:{node.line}: cyclic YAML alias is not allowed")
            return False
        visits += 1
        if visits > max_visits:
            problems.append(f"{file}: YAML alias expansion exceeds safety budget ({max_visits} nodes)")
            return False
        active.add(nid)
        try:
            first_seen = nid not in checked
            checked.add(nid)
            if isinstance(node, MappingNode):
                seen_keys: dict[str, str] = {}
                for key_node, val_node in node.value:
                    if not _validate(key_node):
                        return False
                    if first_seen:
                        if not isinstance(key_node, ScalarNode):
                            problems.append(f"{file}:{key_node.line}: non-scalar YAML mapping key is not allowed")
                        elif key_node.value == "<<" or key_node.explicit_tag == _MERGE_TAG:
                            problems.append(f"{file}:{key_node.line}: YAML merge key '<<' is not allowed in workflow YAML")
                        else:
                            low = key_node.value.lower()
                            if low in seen_keys:
                                problems.append(f"{file}:{key_node.line}: duplicate YAML mapping key: {key_node.value}")
                            else:
                                seen_keys[low] = key_node.value
                    if not _validate(val_node):
                        return False
            elif isinstance(node, SequenceNode):
                for item in node.value:
                    if not _validate(item):
                        return False
            elif isinstance(node, ScalarNode):
                blen = byte_lengths.get(nid)
                if blen is None:
                    blen = len(node.value.encode("utf-8"))
                    byte_lengths[nid] = blen
                expanded_bytes += blen
                if expanded_bytes > max_decoded_bytes:
                    problems.append(f"{file}: YAML decoded text exceeds safety budget ({max_decoded_bytes} bytes)")
                    return False
                if (
                    first_seen
                    and reject_escaped_double_quotes
                    and node.style == '"'
                    and "\\" in normalized[node.start : node.end]
                ):
                    problems.append(
                        f"{file}:{node.line}: escaped double-quoted YAML keys or values are not supported by "
                        "this policy; use literal keys and scalar values"
                    )
            return True
        finally:
            active.remove(nid)

    return _doc(None, problems, True) if not _validate(root) else _doc(root, problems, False)


def mapping_entries(
    mapping: MappingNode, key: str | None = None, *, case_insensitive: bool = False
) -> list[tuple[int, ScalarNode, YamlNode]]:
    """Return ``(pair_index, key_node, value_node)`` for scalar keys in ``mapping``."""
    target = key.lower() if (key is not None and case_insensitive) else key
    return [
        (idx, k, v)
        for idx, (k, v) in enumerate(mapping.value)
        if isinstance(k, ScalarNode) and (target is None or (k.value.lower() if case_insensitive else k.value) == target)
    ]


def mapping_get_pair(mapping: MappingNode, key: str) -> tuple[ScalarNode, YamlNode] | None:
    """Return the first ``(key_node, value_node)`` for ``key`` in ``mapping``, or ``None``."""
    for key_node, val_node in mapping.value:
        if isinstance(key_node, ScalarNode) and key_node.value == key:
            return key_node, val_node
    return None


def mapping_get(mapping: MappingNode, key: str) -> YamlNode | None:
    """Return the first value node for ``key`` in ``mapping``, or ``None``."""
    pair = mapping_get_pair(mapping, key)
    return pair[1] if pair is not None else None


def _iter_nodes(root: YamlNode, *, max_visits: int) -> Iterator[tuple[tuple[int, int] | None, YamlNode]]:
    visits = 0
    active: set[int] = set()

    def _walk(node: YamlNode, slot: tuple[int, int] | None) -> Iterator[tuple[tuple[int, int] | None, YamlNode]]:
        nonlocal visits
        nid = id(node)
        if nid in active:
            raise ValueError("cyclic YAML alias encountered during AST traversal")
        visits += 1
        if visits > max_visits:
            raise ValueError(f"YAML traversal exceeded safety budget ({max_visits} nodes)")
        active.add(nid)
        try:
            yield slot, node
            if isinstance(node, MappingNode):
                for idx, (k, v) in enumerate(node.value):
                    yield from _walk(k, None)
                    yield from _walk(v, (nid, idx))
            elif isinstance(node, SequenceNode):
                for item in node.value:
                    yield from _walk(item, None)
        finally:
            active.remove(nid)

    yield from _walk(root, None)


def iter_scalar_slots(
    root: YamlNode, *, max_visits: int = MAX_AST_VISITS, max_decoded_bytes: int = MAX_DECODED_BYTES
) -> Iterator[tuple[tuple[int, int] | None, ScalarNode]]:
    """Yield ``(slot, scalar_node)`` for every scalar occurrence in an acyclic AST."""
    decoded_bytes = 0
    byte_lengths: dict[int, int] = {}
    for slot, node in _iter_nodes(root, max_visits=max_visits):
        if isinstance(node, ScalarNode):
            nid = id(node)
            blen = byte_lengths.get(nid)
            if blen is None:
                blen = len(node.value.encode("utf-8"))
                byte_lengths[nid] = blen
            decoded_bytes += blen
            if decoded_bytes > max_decoded_bytes:
                raise ValueError(f"YAML traversal exceeded decoded byte budget ({max_decoded_bytes} bytes)")
            yield slot, node


def iter_mappings(root: YamlNode, *, max_visits: int = MAX_AST_VISITS) -> Iterator[MappingNode]:
    """Yield every ``MappingNode`` in an acyclic AST (bounded by ``max_visits``)."""
    for _slot, node in _iter_nodes(root, max_visits=max_visits):
        if isinstance(node, MappingNode):
            yield node
