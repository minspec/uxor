"""Unit, adversarial, and PyYAML differential tests for tools/lib/workflow_yaml.py and workflow_step.py.

Run: python3 -I -B -m unittest tools/tests/test_workflow_yaml.py
"""

from pathlib import Path
import subprocess
import sys
import time
import unittest

try:
    import yaml as _pyyaml
except ModuleNotFoundError:  # pragma: no cover - contributor machines without PyYAML
    _pyyaml = None

from tools.lib.workflow_yaml import (
    MAX_DECODED_BYTES,
    MappingNode,
    ScalarNode,
    SequenceNode,
    YamlNode,
    iter_scalar_slots,
    mapping_entries,
    mapping_get,
    node_line,
    parse_workflow_yaml,
    scalar_expr_line,
)
from tools.tests.workflow_step import step_in

REPO_ROOT = Path(__file__).resolve().parents[2]


def _normalize_stdlib_ast(node: YamlNode) -> tuple[object, ...]:
    if isinstance(node, ScalarNode):
        return ("S", node.style, node.value, node.line)
    if isinstance(node, SequenceNode):
        return ("L", bool(node.flow_style), [_normalize_stdlib_ast(item) for item in node.value])
    if isinstance(node, MappingNode):
        return (
            "M",
            bool(node.flow_style),
            [(_normalize_stdlib_ast(k), _normalize_stdlib_ast(v)) for k, v in node.value],
        )
    raise TypeError(f"unexpected stdlib AST node: {type(node)!r}")


def _normalize_pyyaml_ast(node: object) -> tuple[object, ...]:
    assert _pyyaml is not None
    if isinstance(node, _pyyaml.ScalarNode):
        return ("S", node.style, node.value, int(node.start_mark.line) + 1)
    if isinstance(node, _pyyaml.SequenceNode):
        return ("L", bool(node.flow_style), [_normalize_pyyaml_ast(item) for item in node.value])
    if isinstance(node, _pyyaml.MappingNode):
        return (
            "M",
            bool(node.flow_style),
            [(_normalize_pyyaml_ast(k), _normalize_pyyaml_ast(v)) for k, v in node.value],
        )
    raise TypeError(f"unexpected PyYAML AST node: {type(node)!r}")


class WorkflowYamlTest(unittest.TestCase):
    def test_runs_under_isolated_no_site_python_with_zero_third_party_imports(self) -> None:
        probe = (
            "import pathlib, sys\n"
            "assert sys.flags.no_site == 1\n"
            "assert sys.flags.isolated == 1\n"
            "sys.path.append(sys.argv[1])\n"
            "from tools.lib.workflow_yaml import parse_workflow_yaml\n"
            "assert 'yaml' not in sys.modules\n"
            "text = (pathlib.Path(sys.argv[1]) / '.github/workflows/ci.yml').read_text(encoding='utf-8')\n"
            "doc = parse_workflow_yaml(text, file='.github/workflows/ci.yml')\n"
            "assert not doc.fatal and doc.root is not None and doc.problems == []\n"
            "print('ok')\n"
        )
        res = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", probe, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "ok")

    def test_preserves_yaml_1_1_booleans_and_keys_as_exact_strings(self) -> None:
        source = "on: push\noff: yes\nflag: false\nempty:\n"
        doc = parse_workflow_yaml(source, file="sample.yml")
        self.assertFalse(doc.fatal)
        self.assertEqual(doc.problems, [])
        assert doc.root is not None

        for key, expected in (("on", "push"), ("off", "yes"), ("flag", "false"), ("empty", "")):
            val = mapping_get(doc.root, key)
            self.assertIsInstance(val, ScalarNode, key)
            assert isinstance(val, ScalarNode)
            self.assertIs(type(val.value), str)
            self.assertEqual(val.value, expected)

    def test_tracks_exact_line_numbers_and_explicit_tags(self) -> None:
        source = (
            "name: Demo\n"
            "permissions:\n"
            "  contents: read\n"
            "  issues: !!str write\n"
            "script: |\n"
            "  echo line1\n"
            "  echo ${{ github.event.title }}\n"
        )
        doc = parse_workflow_yaml(source, file="demo.yml")
        self.assertFalse(doc.fatal)
        assert doc.root is not None

        perms = mapping_get(doc.root, "permissions")
        self.assertIsInstance(perms, MappingNode)
        assert isinstance(perms, MappingNode)
        contents_val = mapping_get(perms, "contents")
        issues_val = mapping_get(perms, "issues")
        assert contents_val is not None and issues_val is not None
        self.assertEqual(node_line(contents_val), 3)
        self.assertFalse(doc.has_explicit_tag(contents_val))
        self.assertEqual(node_line(issues_val), 4)
        self.assertTrue(doc.has_explicit_tag(issues_val))
        self.assertEqual(doc.explicit_tag(issues_val), "tag:yaml.org,2002:str")

        script = mapping_get(doc.root, "script")
        self.assertIsInstance(script, ScalarNode)
        assert isinstance(script, ScalarNode)
        offset = script.value.index("${{")
        self.assertEqual(scalar_expr_line(script, offset), 7)

    def test_rejects_duplicate_mapping_keys_in_block_flow_escaped_and_case_variants(self) -> None:
        cases = (
            ("plain duplicate", "a: 1\na: 2\n", "duplicate YAML mapping key: a"),
            ("flow duplicate", "permissions: { contents: read, contents: write }\n", "duplicate YAML mapping key: contents"),
            (
                "escaped duplicate",
                'permissions:\n  contents: read\n"perm\\u0069ssions": write-all\n',
                "duplicate YAML mapping key: permissions",
            ),
            (
                "case-colliding duplicate",
                "permissions:\n  contents: read\nPermissions: write-all\n",
                "duplicate YAML mapping key: Permissions",
            ),
        )
        for label, source, expected in cases:
            doc = parse_workflow_yaml(source, file="dup.yml")
            self.assertFalse(doc.fatal, label)
            self.assertIn(expected, "\n".join(doc.problems), label)

    def test_rejects_merge_keys_and_non_scalar_keys(self) -> None:
        alias_free_merge_cases = (
            ("plain merge", "permissions:\n  <<: { contents: write }\n"),
            ("tagged merge", "permissions:\n  !!merge <<: { contents: write }\n"),
            ("verbatim tagged merge", "permissions:\n  !<tag:yaml.org,2002:merge> foo: { contents: write }\n"),
            ("quoted merge", 'permissions:\n  "<<": { contents: write }\n'),
            ("escaped merge", 'permissions:\n  "\\x3c\\x3c": { contents: write }\n'),
        )
        for label, source in alias_free_merge_cases:
            doc = parse_workflow_yaml(source, file="merge.yml")
            self.assertIn("YAML merge key '<<' is not allowed", "\n".join(doc.problems), label)

        aliased_merge_cases = (
            ("plain alias merge", "base: &b\n  contents: write\npermissions:\n  <<: *b\n"),
            ("tagged alias merge", "base: &b\n  contents: write\npermissions:\n  !!merge <<: *b\n"),
        )
        for label, source in aliased_merge_cases:
            # With allow_aliases=False (default), alias aborts immediately before downstream traversal
            doc_strict = parse_workflow_yaml(source, file="merge.yml")
            self.assertTrue(doc_strict.fatal, label)
            self.assertIsNone(doc_strict.root, label)
            self.assertIn("YAML alias '*b' is not allowed", "\n".join(doc_strict.problems), label)

            # Even when aliases are permitted (e.g. workflow_step), merge keys are still rejected
            doc_aliased = parse_workflow_yaml(source, file="merge.yml", allow_aliases=True)
            self.assertIn("YAML merge key '<<' is not allowed", "\n".join(doc_aliased.problems), label)

        non_scalar = parse_workflow_yaml("[a, b]: value\n", file="key.yml")
        self.assertIn("non-scalar YAML mapping key is not allowed", "\n".join(non_scalar.problems))

    def test_forbidden_aliases_are_immediately_fatal_and_return_no_ast(self) -> None:
        source = "base: &b\n  contents: write\njobs:\n  test:\n    permissions: *b\n"
        doc = parse_workflow_yaml(source, file="alias.yml", allow_aliases=False)
        self.assertTrue(doc.fatal)
        self.assertIsNone(doc.root)
        self.assertEqual(doc.problems, ["alias.yml:5: YAML alias '*b' is not allowed in workflow YAML"])

    def test_fails_closed_on_syntax_errors_unsupported_yaml_empty_non_mapping_and_multidoc(self) -> None:
        for label, source, expected in (
            ("unclosed flow", "jobs: [1, 2\n", "invalid workflow YAML"),
            ("unclosed flow map", "jobs: { a: 1\n", "invalid workflow YAML"),
            ("double comma in flow", "jobs: [1, , 2]\n", "invalid workflow YAML"),
            ("empty", "", "workflow document must be a YAML mapping"),
            ("comments only", "# nothing here\n", "workflow document must be a YAML mapping"),
            ("sequence root", "- item\n", "workflow document must be a YAML mapping"),
            ("scalar root", "just-a-string\n", "workflow document must be a YAML mapping"),
            ("multi-document", "a: 1\n---\nb: 2\n", "invalid workflow YAML"),
            ("double start marker", "---\n---\na: 1\n", "invalid workflow YAML"),
            ("trailing doc after end marker", "a: 1\n...\nb: 2\n", "invalid workflow YAML"),
            ("undefined alias", "a: *missing\n", "invalid workflow YAML"),
            ("duplicate anchor", "a: &x 1\nb: &x 2\n", "invalid workflow YAML"),
            ("directive", "%YAML 1.2\n---\na: 1\n", "invalid workflow YAML"),
            ("explicit complex key", "? a\n: b\n", "invalid workflow YAML"),
            ("tab indentation", "a:\n\tb: 1\n", "invalid workflow YAML"),
            ("tab after dash before map", "a:\n  -\tk: 1\n", "invalid workflow YAML"),
            ("unsupported escape", 'a: "\\q"\n', "invalid workflow YAML"),
            ("invalid hex escape", 'a: "\\xZZ"\n', "invalid workflow YAML"),
            ("lone surrogate escape", 'a: "\\uD800"\n', "invalid workflow YAML"),
            ("unclosed double quote", 'a: "hello\n', "invalid workflow YAML"),
            ("unclosed single quote", "a: 'hello\n", "invalid workflow YAML"),
            ("invalid block header zero", "a: |0\n  hi\n", "invalid workflow YAML"),
            ("duplicate block chomp", "a: |--\n  hi\n", "invalid workflow YAML"),
            ("block comment without space", "a: |#comment\n  hi\n", "invalid workflow YAML"),
            ("overindented leading blank line", "a: |\n    \n  hi\n", "invalid workflow YAML"),
            ("trailing garbage after quote", 'a: "hello" extra\n', "invalid workflow YAML"),
            ("trailing garbage after flow", "a: [1, 2] extra\n", "invalid workflow YAML"),
            ("tagged alias", "a: &x 1\nb: !!str *x\n", "invalid workflow YAML"),
            ("duplicate tag", "a: !!str !!int 1\n", "invalid workflow YAML"),
            ("named tag handle", "a: !custom!tag 1\n", "invalid workflow YAML"),
            ("control char NUL", "a: hi\x00there\n", "invalid workflow YAML"),
            ("reserved indicator @", "a: @bad\n", "invalid workflow YAML"),
            ("reserved indicator backtick", "a: `bad\n", "invalid workflow YAML"),
            ("inline nested colon", "a: b: c\n", "invalid workflow YAML"),
            ("bad dedent", "a:\n    x: 1\n  y: 2\n", "invalid workflow YAML"),
            ("missing colon in mapping", "a: 1\nnot-a-key\n", "invalid workflow YAML"),
        ):
            doc = parse_workflow_yaml(source, file="bad.yml")
            self.assertTrue(doc.fatal, label)
            self.assertIsNone(doc.root, label)
            self.assertIn(expected, "\n".join(doc.problems), label)

    def test_fails_closed_quickly_on_cycles_alias_bombs_wide_fanout_and_deep_nesting(self) -> None:
        cyclic = "a: &a\n  self: *a\n"
        doc_cycle_strict = parse_workflow_yaml(cyclic, file="cycle.yml")
        self.assertTrue(doc_cycle_strict.fatal)
        self.assertIsNone(doc_cycle_strict.root)
        self.assertIn("YAML alias '*a' is not allowed", "\n".join(doc_cycle_strict.problems))

        doc_cycle = parse_workflow_yaml(cyclic, file="cycle.yml", allow_aliases=True)
        self.assertTrue(doc_cycle.fatal)
        self.assertIsNone(doc_cycle.root)
        self.assertIn("cyclic YAML alias is not allowed", "\n".join(doc_cycle.problems))

        bomb = (
            "a: &a [x, x, x, x, x, x, x, x, x, x]\n"
            "b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a, *a]\n"
            "c: &c [*b, *b, *b, *b, *b, *b, *b, *b, *b, *b]\n"
            "d: &d [*c, *c, *c, *c, *c, *c, *c, *c, *c, *c]\n"
            "e: &e [*d, *d, *d, *d, *d, *d, *d, *d, *d, *d]\n"
        )
        started = time.monotonic()
        doc_bomb = parse_workflow_yaml(bomb, file="bomb.yml", allow_aliases=True)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.1, "alias bomb must fail closed immediately without hanging")
        self.assertTrue(doc_bomb.fatal)
        self.assertIsNone(doc_bomb.root)
        self.assertIn("YAML alias expansion exceeds safety budget", "\n".join(doc_bomb.problems))

        # Wide-fanout large-scalar alias bomb: tiny node count (~70 nodes), huge decoded amplification (> 4 MiB)
        chunk = "A" * 65_536
        refs = ", ".join(["*big"] * 64)
        wide_fanout = f'big: &big "{chunk}"\nfanout: [{refs}]\n'

        started = time.monotonic()
        doc_wide_strict = parse_workflow_yaml(wide_fanout, file="wide.yml", allow_aliases=False)
        elapsed_strict = time.monotonic() - started
        self.assertLess(elapsed_strict, 0.1, "strict mode must abort on first alias immediately")
        self.assertTrue(doc_wide_strict.fatal)
        self.assertIsNone(doc_wide_strict.root)
        self.assertIn("YAML alias '*big' is not allowed", "\n".join(doc_wide_strict.problems))

        started = time.monotonic()
        doc_wide_aliased = parse_workflow_yaml(wide_fanout, file="wide.yml", allow_aliases=True)
        elapsed_aliased = time.monotonic() - started
        self.assertLess(elapsed_aliased, 0.1, "aliased mode must enforce cumulative decoded-byte budget immediately")
        self.assertTrue(doc_wide_aliased.fatal)
        self.assertIsNone(doc_wide_aliased.root)
        self.assertIn(f"YAML decoded text exceeds safety budget ({MAX_DECODED_BYTES} bytes)", "\n".join(doc_wide_aliased.problems))

        # Cumulative decoded-byte budget also applies without aliases during parsing
        oversized = f"payload: {'X' * 2048}\n"
        doc_oversized = parse_workflow_yaml(oversized, file="big.yml", max_decoded_bytes=1024)
        self.assertTrue(doc_oversized.fatal)
        self.assertIsNone(doc_oversized.root)
        self.assertIn("YAML decoded text exceeds safety budget (1024 bytes)", "\n".join(doc_oversized.problems))

        deep = "[" * 200 + "]" * 200 + "\n"
        doc_deep = parse_workflow_yaml(deep, file="deep.yml")
        self.assertTrue(doc_deep.fatal)
        self.assertIsNone(doc_deep.root)
        self.assertIn("exceeds depth limit", "\n".join(doc_deep.problems))

    def test_handles_bom_crlf_unicode_and_escaped_double_quoted_detection(self) -> None:
        source = '\ufeff# café\r\nplain: \\u0073\r\nsingle: \'\\u0073\'\r\ndouble: "\\u0073"\r\n'
        doc = parse_workflow_yaml(source, file="escapes.yml")
        self.assertFalse(doc.fatal)
        self.assertEqual(len(doc.problems), 1)
        self.assertIn("escapes.yml:4: escaped double-quoted YAML", doc.problems[0])
        assert doc.root is not None
        double_val = mapping_get(doc.root, "double")
        assert isinstance(double_val, ScalarNode)
        self.assertEqual(double_val.value, "s")

    def test_iter_scalar_slots_distinguishes_aliased_positions_and_enforces_byte_budget(self) -> None:
        source = "first: &k secret-value\nsecond: *k\n"
        doc = parse_workflow_yaml(source, file="alias.yml", allow_aliases=True)
        self.assertFalse(doc.fatal)
        assert doc.root is not None
        slots = [slot for slot, node in iter_scalar_slots(doc.root) if node.value == "secret-value"]
        self.assertEqual(len(slots), 2)
        self.assertNotEqual(slots[0], slots[1])

        with self.assertRaisesRegex(ValueError, "decoded byte budget"):
            list(iter_scalar_slots(doc.root, max_decoded_bytes=10))

    def test_mapping_entries_returns_all_duplicates_and_supports_case_insensitive_lookup(self) -> None:
        source = "Permissions: read-all\npermissions: write-all\n"
        doc = parse_workflow_yaml(source, file="case.yml")
        assert doc.root is not None
        entries = mapping_entries(doc.root, "permissions", case_insensitive=True)
        self.assertEqual(len(entries), 2)
        self.assertEqual([node.value for _, _, node in entries if isinstance(node, ScalarNode)], ["read-all", "write-all"])

    def test_all_repository_workflows_parse_cleanly_without_structural_problems(self) -> None:
        workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreater(len(workflows), 0)
        for wf in workflows:
            doc = parse_workflow_yaml(wf.read_text(encoding="utf-8"), file=f".github/workflows/{wf.name}")
            self.assertFalse(doc.fatal, wf.name)
            self.assertIsNotNone(doc.root, wf.name)
            self.assertEqual(doc.problems, [], wf.name)

    def test_differential_parity_against_pyyaml_across_all_workflows_and_constructs(self) -> None:
        if _pyyaml is None:
            self.skipTest("PyYAML not installed in this Python environment")

        # 1. Exact AST parity (node types, flow_style, scalar styles, decoded values, 1-based lines) on all real workflows
        workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreater(len(workflows), 0)
        for wf in workflows:
            text = wf.read_text(encoding="utf-8")
            doc = parse_workflow_yaml(text, file=f".github/workflows/{wf.name}")
            self.assertFalse(doc.fatal, wf.name)
            assert doc.root is not None
            py_root = _pyyaml.compose(text, Loader=_pyyaml.BaseLoader)
            self.assertEqual(_normalize_stdlib_ast(doc.root), _normalize_pyyaml_ast(py_root), wf.name)

        # 2. Exact AST parity on rich YAML 1.2 constructs
        synthetic_cases = (
            ("doc_markers", "---\na: 1\nb: 2\n...\n"),
            ("all_escapes", 'a: "\\0\\a\\b\\t\\n\\v\\f\\r\\e\\ \\"\\/\\\\\\N\\_\\L\\P\\x41\\u0042\\U00000043"\n'),
            ("line_continuations", 'a: "hello\\\n    world"\nb: "hello\\\n\n    world"\n'),
            ("multiline_quoted", 'a: "hello  \n    world\n\n    again"\nb: \'it\'\'s  \n    fine\n\n    yes\'\n'),
            ("multiline_plain", "a: hello\n  world\n\n  again\n"),
            ("block_chomps_and_indent", "a: |\n  x\n\nb: |-\n  x\n\nc: |+\n  x\n\nd: |2-\n    ind\n  norm\n"),
            ("block_folded", "a: >\n  one\n  two\n\n    code1\n    code2\n\n  three\nb: >-\n  four\n  five\n"),
            ("block_empty_and_spaces", "a: |\n\nb: |+\n\nc: |\n  hi\n    \n  there\n"),
            ("indentless_and_compact_seq", "a:\n- x\n- y: 1\n  z: 2\nb:\n  - - 1\n    - 2\n"),
            ("flow_collections", 'a: [1, { b: "c, d", e: [f, g,] }, h: i]\n'),
            ("anchors_aliases_tags", "a: &x\n  !!str k: v\nb: *x\nc: !<tag:yaml.org,2002:str> hi\n"),
            ("urls_comments_dashes", "url: https://example.com:8080/a#frag # comment\nflag: --verbose\n"),
        )
        for label, src in synthetic_cases:
            doc = parse_workflow_yaml(src, file=f"{label}.yml", allow_aliases=True, reject_escaped_double_quotes=False)
            self.assertFalse(doc.fatal, f"{label}: {doc.problems}")
            assert doc.root is not None
            py_root = _pyyaml.compose(src, Loader=_pyyaml.BaseLoader)
            self.assertEqual(_normalize_stdlib_ast(doc.root), _normalize_pyyaml_ast(py_root), label)


class WorkflowStepTest(unittest.TestCase):
    def test_reads_block_flow_escaped_and_anchored_steps(self) -> None:
        flow_wf = (
            "on: push\n"
            "jobs:\n"
            "  build:\n"
            '    steps: [{ id: run-it, name: "Build \\"App\\"", run: "echo hello\\nworld" }]\n'
        )
        found = step_in(flow_wf, "build", "run-it")
        self.assertEqual(found, {"name": 'Build "App"', "line": 4, "run": "echo hello\nworld"})

        anchored_wf = (
            "on: push\n"
            "jobs:\n"
            "  first:\n"
            "    steps: &shared\n"
            "      - id: verify\n"
            "        name: Verify\n"
            "        run: |\n"
            "          echo one\n"
            "          echo two\n"
            "  second:\n"
            "    steps: *shared\n"
        )
        second = step_in(anchored_wf, "second", "verify")
        self.assertEqual(second, {"name": "Verify", "line": 7, "run": "echo one\necho two"})

        folded_wf = (
            "on: push\n"
            "jobs:\n"
            "  fold:\n"
            "    steps:\n"
            "      - id: cmd\n"
            "        run: >-\n"
            "          echo\n"
            "          folded\n"
        )
        folded = step_in(folded_wf, "fold", "cmd")
        self.assertEqual(folded, {"name": None, "line": 6, "run": "echo folded"})

    def test_returns_none_for_missing_step_invalid_yaml_or_cyclic_alias(self) -> None:
        self.assertIsNone(step_in("on: push\njobs:\n  a:\n    steps: []\n", "a", "missing"))
        self.assertIsNone(step_in("on: [unclosed\n", "a", "missing"))
        self.assertIsNone(step_in("jobs: &a\n  self: *a\n", "self", "x"))


if __name__ == "__main__":
    unittest.main()
