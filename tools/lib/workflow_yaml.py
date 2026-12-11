"""Fail-closed PyYAML AST parser and traversal helpers for GitHub Actions workflows.

Parses workflow YAML strictly with ``yaml.compose(..., Loader=...)`` subclassing
``yaml.BaseLoader`` so every scalar stays an exact string (no YAML 1.1 ``on``/``off``
boolean coercion) and every AST node retains its 1-based source line number.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import yaml

MAX_AST_NODES = 20_000
MAX_AST_VISITS = 20_000
MAX_AST_DEPTH = 64

_MERGE_TAG = "tag:yaml.org,2002:merge"


@dataclass
class _ComposeState:
    max_nodes: int
    max_depth: int
    node_count: int = 0
    depth: int = 0
    explicit_tags: dict[int, str] = field(default_factory=dict)
    anchors: dict[int, str] = field(default_factory=dict)
    alias_references: list[tuple[int, str]] = field(default_factory=list)


@dataclass
class WorkflowDocument:
    """Composed PyYAML AST for a workflow file plus fail-closed structural diagnostics."""

    source: str
    root: yaml.MappingNode | None
    problems: list[str]
    fatal: bool
    explicit_tags: dict[int, str]
    anchors: dict[int, str]
    alias_references: list[tuple[int, str]]

    def has_explicit_tag(self, node: yaml.Node) -> bool:
        """Return True when ``node`` carried an explicit YAML tag (for example ``!!str``)."""
        return id(node) in self.explicit_tags

    def explicit_tag(self, node: yaml.Node) -> str | None:
        """Return the explicit YAML tag written on ``node``, or ``None`` if implicit."""
        return self.explicit_tags.get(id(node))

    def raw_slice(self, node: yaml.Node) -> str:
        """Return the exact raw normalized source slice for ``node``."""
        return _raw_slice(self.source, node)

    def has_escaped_double_quotes(self, node: yaml.ScalarNode) -> bool:
        """Return True when ``node`` is double-quoted and contains a YAML backslash escape."""
        return node.style == '"' and "\\" in _raw_slice(self.source, node)


def _raw_slice(source: str, node: yaml.Node) -> str:
    start = node.start_mark.index if node.start_mark is not None else 0
    end = node.end_mark.index if node.end_mark is not None else start
    return source[start:end]


def node_line(node: yaml.Node) -> int:
    """Return the 1-based start line number of a PyYAML AST node."""
    if node.start_mark is None:
        return 1
    return int(node.start_mark.line) + 1


def scalar_expr_line(node: yaml.ScalarNode, char_offset: int) -> int:
    """Return the 1-based line number of ``char_offset`` inside a decoded scalar node."""
    base = node_line(node) + (1 if node.style in ("|", ">") else 0)
    return base + node.value[:char_offset].count("\n")


def _make_loader(state: _ComposeState) -> type[yaml.BaseLoader]:
    class _WorkflowLoader(yaml.BaseLoader):
        def compose_node(self, parent: Any, index: Any) -> yaml.Node:
            state.node_count += 1
            if state.node_count > state.max_nodes:
                event = self.peek_event()
                raise yaml.composer.ComposerError(
                    None,
                    None,
                    f"YAML document exceeds node limit ({state.max_nodes})",
                    event.start_mark,
                )
            state.depth += 1
            if state.depth > state.max_depth:
                event = self.peek_event()
                raise yaml.composer.ComposerError(
                    None,
                    None,
                    f"YAML nesting exceeds depth limit ({state.max_depth})",
                    event.start_mark,
                )
            try:
                if self.check_event(yaml.AliasEvent):
                    event = self.peek_event()
                    line = int(event.start_mark.line) + 1 if event.start_mark is not None else 1
                    state.alias_references.append((line, str(event.anchor)))
                    return super().compose_node(parent, index)
                event = self.peek_event()
                explicit_tag = event.tag
                anchor = event.anchor
                node = super().compose_node(parent, index)
                if explicit_tag is not None:
                    state.explicit_tags[id(node)] = str(explicit_tag)
                if anchor is not None:
                    state.anchors[id(node)] = str(anchor)
                return node
            finally:
                state.depth -= 1

    return _WorkflowLoader


def _format_yaml_error(file: str, exc: yaml.YAMLError) -> str:
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    problem = getattr(exc, "problem", None)
    detail = str(problem) if problem else str(exc).splitlines()[0]
    if mark is not None:
        return f"{file}:{int(mark.line) + 1}: invalid workflow YAML: {detail}"
    return f"{file}: invalid workflow YAML: {detail}"


def parse_workflow_yaml(
    source: str,
    *,
    file: str = "<workflow>",
    allow_aliases: bool = False,
    reject_escaped_double_quotes: bool = True,
    max_nodes: int = MAX_AST_NODES,
    max_visits: int = MAX_AST_VISITS,
    max_depth: int = MAX_AST_DEPTH,
) -> WorkflowDocument:
    """Compose ``source`` into a fail-closed PyYAML AST and run structural integrity checks.

    Checks enforced on every parsed workflow document:
    - Single YAML document with valid syntax, bounded node count and bounded nesting depth.
    - Root node must be a YAML mapping.
    - No cyclic aliases and bounded alias-expansion visit count.
    - Scalar-only mapping keys (rejects sequence/mapping keys).
    - No YAML merge keys (``<<`` or ``!!merge``).
    - No duplicate mapping keys at any nesting level.
    - Optionally rejects YAML aliases (``allow_aliases=False``) and backslash-escaped
      double-quoted scalars (``reject_escaped_double_quotes=True``).
    """
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.startswith("\ufeff"):
        normalized = normalized[1:]

    state = _ComposeState(max_nodes=max_nodes, max_depth=max_depth)
    problems: list[str] = []

    try:
        root = yaml.compose(normalized, Loader=_make_loader(state))
    except yaml.YAMLError as exc:
        return WorkflowDocument(
            source=normalized,
            root=None,
            problems=[_format_yaml_error(file, exc)],
            fatal=True,
            explicit_tags=state.explicit_tags,
            anchors=state.anchors,
            alias_references=state.alias_references,
        )
    except RecursionError:
        return WorkflowDocument(
            source=normalized,
            root=None,
            problems=[f"{file}: invalid workflow YAML: nesting depth exceeds parser limit"],
            fatal=True,
            explicit_tags=state.explicit_tags,
            anchors=state.anchors,
            alias_references=state.alias_references,
        )

    if root is None or not isinstance(root, yaml.MappingNode):
        return WorkflowDocument(
            source=normalized,
            root=None,
            problems=[f"{file}: workflow document must be a YAML mapping"],
            fatal=True,
            explicit_tags=state.explicit_tags,
            anchors=state.anchors,
            alias_references=state.alias_references,
        )

    visits = 0
    active: set[int] = set()
    checked_nodes: set[int] = set()

    def _validate(node: yaml.Node) -> bool:
        nonlocal visits
        node_id = id(node)
        if node_id in active:
            problems.append(f"{file}:{node_line(node)}: cyclic YAML alias is not allowed")
            return False
        visits += 1
        if visits > max_visits:
            problems.append(f"{file}: YAML alias expansion exceeds safety budget ({max_visits} nodes)")
            return False

        active.add(node_id)
        try:
            first_seen = node_id not in checked_nodes
            checked_nodes.add(node_id)

            if isinstance(node, yaml.MappingNode):
                seen_keys: dict[str, str] = {}
                for key_node, val_node in node.value:
                    if not _validate(key_node):
                        return False
                    if first_seen:
                        if not isinstance(key_node, yaml.ScalarNode):
                            problems.append(f"{file}:{node_line(key_node)}: non-scalar YAML mapping key is not allowed")
                        elif (
                            key_node.value == "<<"
                            or key_node.tag == _MERGE_TAG
                            or state.explicit_tags.get(id(key_node)) == _MERGE_TAG
                        ):
                            problems.append(
                                f"{file}:{node_line(key_node)}: YAML merge key '<<' is not allowed in workflow YAML"
                            )
                        else:
                            normalized_key = key_node.value.lower()
                            if normalized_key in seen_keys:
                                problems.append(
                                    f"{file}:{node_line(key_node)}: duplicate YAML mapping key: {key_node.value}"
                                )
                            else:
                                seen_keys[normalized_key] = key_node.value
                    if not _validate(val_node):
                        return False
            elif isinstance(node, yaml.SequenceNode):
                for item in node.value:
                    if not _validate(item):
                        return False
            elif isinstance(node, yaml.ScalarNode):
                if (
                    first_seen
                    and reject_escaped_double_quotes
                    and node.style == '"'
                    and "\\" in _raw_slice(normalized, node)
                ):
                    problems.append(
                        f"{file}:{node_line(node)}: escaped double-quoted YAML keys or values are not supported by "
                        "this policy; use literal keys and scalar values"
                    )
            return True
        finally:
            active.remove(node_id)

    if not _validate(root):
        return WorkflowDocument(
            source=normalized,
            root=None,
            problems=problems,
            fatal=True,
            explicit_tags=state.explicit_tags,
            anchors=state.anchors,
            alias_references=state.alias_references,
        )

    if not allow_aliases:
        for alias_line, anchor_name in state.alias_references:
            problems.append(f"{file}:{alias_line}: YAML alias '*{anchor_name}' is not allowed in workflow YAML")

    return WorkflowDocument(
        source=normalized,
        root=root,
        problems=problems,
        fatal=False,
        explicit_tags=state.explicit_tags,
        anchors=state.anchors,
        alias_references=state.alias_references,
    )


def mapping_entries(
    mapping: yaml.MappingNode,
    key: str | None = None,
    *,
    case_insensitive: bool = False,
) -> list[tuple[int, yaml.ScalarNode, yaml.Node]]:
    """Return ``(pair_index, key_node, value_node)`` for scalar keys in ``mapping``."""
    target = key.lower() if (key is not None and case_insensitive) else key
    entries: list[tuple[int, yaml.ScalarNode, yaml.Node]] = []
    for pair_idx, (key_node, val_node) in enumerate(mapping.value):
        if not isinstance(key_node, yaml.ScalarNode):
            continue
        candidate = key_node.value.lower() if case_insensitive else key_node.value
        if target is None or candidate == target:
            entries.append((pair_idx, key_node, val_node))
    return entries


def mapping_get_pair(mapping: yaml.MappingNode, key: str) -> tuple[yaml.ScalarNode, yaml.Node] | None:
    """Return the first ``(key_node, value_node)`` for ``key`` in ``mapping``, or ``None``."""
    for key_node, val_node in mapping.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == key:
            return key_node, val_node
    return None


def mapping_get(mapping: yaml.MappingNode, key: str) -> yaml.Node | None:
    """Return the first value node for ``key`` in ``mapping``, or ``None``."""
    pair = mapping_get_pair(mapping, key)
    return pair[1] if pair is not None else None


def iter_scalar_slots(
    root: yaml.Node,
    *,
    max_visits: int = MAX_AST_VISITS,
) -> Iterator[tuple[tuple[int, int] | None, yaml.ScalarNode]]:
    """Yield ``(slot, scalar_node)`` for every scalar occurrence in an acyclic AST.

    ``slot`` is ``(id(parent_mapping), pair_index)`` when the scalar is a mapping value and
    ``None`` for keys or sequence elements.
    """
    visits = 0
    active: set[int] = set()

    def _walk(node: yaml.Node, slot: tuple[int, int] | None) -> Iterator[tuple[tuple[int, int] | None, yaml.ScalarNode]]:
        nonlocal visits
        node_id = id(node)
        if node_id in active:
            raise ValueError("cyclic YAML alias encountered during AST traversal")
        visits += 1
        if visits > max_visits:
            raise ValueError(f"YAML traversal exceeded safety budget ({max_visits} nodes)")
        active.add(node_id)
        try:
            if isinstance(node, yaml.ScalarNode):
                yield slot, node
            elif isinstance(node, yaml.MappingNode):
                for pair_idx, (key_node, val_node) in enumerate(node.value):
                    yield from _walk(key_node, None)
                    yield from _walk(val_node, (node_id, pair_idx))
            elif isinstance(node, yaml.SequenceNode):
                for item in node.value:
                    yield from _walk(item, None)
        finally:
            active.remove(node_id)

    yield from _walk(root, None)


def iter_mappings(
    root: yaml.Node,
    *,
    max_visits: int = MAX_AST_VISITS,
) -> Iterator[yaml.MappingNode]:
    """Yield every ``MappingNode`` in an acyclic AST (bounded by ``max_visits``)."""
    visits = 0
    active: set[int] = set()

    def _walk(node: yaml.Node) -> Iterator[yaml.MappingNode]:
        nonlocal visits
        node_id = id(node)
        if node_id in active:
            raise ValueError("cyclic YAML alias encountered during AST traversal")
        visits += 1
        if visits > max_visits:
            raise ValueError(f"YAML traversal exceeded safety budget ({max_visits} nodes)")
        active.add(node_id)
        try:
            if isinstance(node, yaml.MappingNode):
                yield node
                for key_node, val_node in node.value:
                    yield from _walk(key_node)
                    yield from _walk(val_node)
            elif isinstance(node, yaml.SequenceNode):
                for item in node.value:
                    yield from _walk(item)
        finally:
            active.remove(node_id)

    yield from _walk(root)
