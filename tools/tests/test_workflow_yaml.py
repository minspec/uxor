"""Unit and adversarial tests for tools/lib/workflow_yaml.py and tools/tests/workflow_step.py.

Run: python3 -B -m unittest tools/tests/test_workflow_yaml.py
"""

from pathlib import Path
import time
import unittest

import yaml

from tools.lib.workflow_yaml import (
    iter_scalar_slots,
    mapping_entries,
    mapping_get,
    node_line,
    parse_workflow_yaml,
    scalar_expr_line,
)
from tools.tests.workflow_step import step_in

REPO_ROOT = Path(__file__).resolve().parents[2]


class WorkflowYamlTest(unittest.TestCase):
    def test_base_loader_preserves_yaml_1_1_booleans_and_keys_as_exact_strings(self) -> None:
        source = "on: push\noff: yes\nflag: false\nempty:\n"
        doc = parse_workflow_yaml(source, file="sample.yml")
        self.assertFalse(doc.fatal)
        self.assertEqual(doc.problems, [])
        assert doc.root is not None

        for key, expected in (("on", "push"), ("off", "yes"), ("flag", "false"), ("empty", "")):
            val = mapping_get(doc.root, key)
            self.assertIsInstance(val, yaml.ScalarNode, key)
            assert isinstance(val, yaml.ScalarNode)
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
        self.assertIsInstance(perms, yaml.MappingNode)
        assert isinstance(perms, yaml.MappingNode)
        contents_val = mapping_get(perms, "contents")
        issues_val = mapping_get(perms, "issues")
        assert contents_val is not None and issues_val is not None
        self.assertEqual(node_line(contents_val), 3)
        self.assertFalse(doc.has_explicit_tag(contents_val))
        self.assertEqual(node_line(issues_val), 4)
        self.assertTrue(doc.has_explicit_tag(issues_val))

        script = mapping_get(doc.root, "script")
        self.assertIsInstance(script, yaml.ScalarNode)
        assert isinstance(script, yaml.ScalarNode)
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
        merge_cases = (
            ("plain merge", "base: &b\n  contents: write\npermissions:\n  <<: *b\n"),
            ("tagged merge", "base: &b\n  contents: write\npermissions:\n  !!merge <<: *b\n"),
            ("quoted merge", 'base: &b\n  contents: write\npermissions:\n  "<<": *b\n'),
            ("escaped merge", 'base: &b\n  contents: write\npermissions:\n  "\\x3c\\x3c": *b\n'),
        )
        for label, source in merge_cases:
            doc = parse_workflow_yaml(source, file="merge.yml")
            self.assertIn("YAML merge key '<<' is not allowed", "\n".join(doc.problems), label)

        non_scalar = parse_workflow_yaml("[a, b]: value\n", file="key.yml")
        self.assertIn("non-scalar YAML mapping key is not allowed", "\n".join(non_scalar.problems))

    def test_fails_closed_on_syntax_errors_empty_non_mapping_and_multidoc(self) -> None:
        for label, source, expected in (
            ("unclosed flow", "jobs: [1, 2\n", "invalid workflow YAML"),
            ("empty", "", "workflow document must be a YAML mapping"),
            ("comments only", "# nothing here\n", "workflow document must be a YAML mapping"),
            ("sequence root", "- item\n", "workflow document must be a YAML mapping"),
            ("scalar root", "just-a-string\n", "workflow document must be a YAML mapping"),
            ("multi-document", "a: 1\n---\nb: 2\n", "invalid workflow YAML"),
            ("undefined alias", "a: *missing\n", "invalid workflow YAML"),
            ("duplicate anchor", "a: &x 1\nb: &x 2\n", "invalid workflow YAML"),
        ):
            doc = parse_workflow_yaml(source, file="bad.yml")
            self.assertTrue(doc.fatal, label)
            self.assertIsNone(doc.root, label)
            self.assertIn(expected, "\n".join(doc.problems), label)

    def test_fails_closed_quickly_on_cyclic_aliases_alias_bombs_and_deep_nesting(self) -> None:
        cyclic = "a: &a\n  self: *a\n"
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
        self.assertLess(elapsed, 2.0, "alias bomb must fail closed immediately without hanging")
        self.assertTrue(doc_bomb.fatal)
        self.assertIsNone(doc_bomb.root)
        self.assertIn("YAML alias expansion exceeds safety budget", "\n".join(doc_bomb.problems))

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
        assert isinstance(double_val, yaml.ScalarNode)
        self.assertEqual(double_val.value, "s")

    def test_iter_scalar_slots_distinguishes_aliased_node_positions(self) -> None:
        source = "first: &k secret-value\nsecond: *k\n"
        doc = parse_workflow_yaml(source, file="alias.yml", allow_aliases=True)
        self.assertFalse(doc.fatal)
        assert doc.root is not None
        slots = [slot for slot, node in iter_scalar_slots(doc.root) if node.value == "secret-value"]
        self.assertEqual(len(slots), 2)
        self.assertNotEqual(slots[0], slots[1])

    def test_mapping_entries_returns_all_duplicates_and_supports_case_insensitive_lookup(self) -> None:
        source = "Permissions: read-all\npermissions: write-all\n"
        doc = parse_workflow_yaml(source, file="case.yml")
        assert doc.root is not None
        entries = mapping_entries(doc.root, "permissions", case_insensitive=True)
        self.assertEqual(len(entries), 2)
        self.assertEqual([node.value for _, _, node in entries if isinstance(node, yaml.ScalarNode)], ["read-all", "write-all"])

    def test_all_repository_workflows_parse_cleanly_without_structural_problems(self) -> None:
        workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreater(len(workflows), 0)
        for wf in workflows:
            doc = parse_workflow_yaml(wf.read_text(encoding="utf-8"), file=f".github/workflows/{wf.name}")
            self.assertFalse(doc.fatal, wf.name)
            self.assertIsNotNone(doc.root, wf.name)
            self.assertEqual(doc.problems, [], wf.name)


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
