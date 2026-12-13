"""AST ratchet and structural-perturbation tests guarding against ad-hoc regex scraping
of structured formats (HTML/DOM, YAML, Twig) in repository tools and browser specs.

Run: python3 -B -m unittest tools/tests/test_structured_parsers.py
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.lib.js_ast import tokenize_js  # noqa: E402
from tools.tests.workflow_step import load_yaml, workflow_jobs  # noqa: E402

_RE_CALL_NAMES = frozenset(
    {
        "compile",
        "search",
        "match",
        "fullmatch",
        "findall",
        "finditer",
        "sub",
        "subn",
        "split",
        "assertRegex",
        "assertNotRegex",
    }
)

_HTML_TAG_MARKERS: tuple[str, ...] = (
    "<html",
    "<head",
    "</head",
    "<body",
    "</body",
    "<script",
    "</script",
    "<style",
    "</style",
    "<link",
    "<form",
    "<div",
    "<input",
    "<section",
    "</section",
    "<pre",
    "</pre",
    "<code",
    "</code",
    "<h[1-6]",
    "<[^>]+>",
    "\\bhref\\s*=",
    "<twig:",
)

_YAML_STRUCTURE_RE = re.compile(
    r"(?:\^ *\{\d+(?:,\d*)?\}|\^ {2,})(?:- )?"
    r"(?:jobs|steps|needs|runs-on|uses|name|if|with|env|permissions|dependency-name|project|directory|"
    r"working-directory|ini-values|fetch-depth|fail-fast|pull_request|schedule|cooldown):"
    r"|(?:\^jobs:\\s\*\$|\^multi-ecosystem-groups:)"
)

# Exact shrinking allowlist:
# - Security negative-assertion regexes verifying rendered text/HTML contains no raw XSS tags.
# - The three Twig-tag scanners slated for replacement by the 0.5.0 AST architecture graph.
# Any new structured HTML/YAML regex fails CI immediately; retiring an entry requires tightening this map.
ALLOWED_PYTHON_STRUCTURED_REGEXES: dict[str, int] = {
    "tools/ci/select_browser_tests.py": 1,  # Twig component tag edge scanner (slated for 0.5.0 AST graph)
    "tools/icon_lint.py": 1,  # Twig icon component scanner (slated for 0.5.0 AST graph)
    "tools/recipe_contracts.py": 2,  # Twig component & icon contract scanners (slated for 0.5.0 AST graph)
    "tools/tests/test_verification_docs.py": 1,  # Negative XSS assertion (<script) on guide output
}

ALLOWED_JS_STRUCTURED_REGEXES: dict[str, int] = {
    "tests/e2e/editor.spec.ts": 1,  # Negative XSS assertion on pasted rich-text HTML
    "tests/e2e/hostile-props.spec.ts": 1,  # Negative XSS assertion on textarea value
    "tests/e2e/lab.markdown-editor.spec.ts": 1,  # Negative XSS assertion on preview output
    "tests/e2e/markdown-editor.spec.ts": 1,  # Negative XSS assertion on sanitized markdown HTML
}


def _load_plant_fault_module():
    spec = importlib.util.spec_from_file_location("plant_fault_mod", REPO_ROOT / "tools/plant-fault.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tracked_source_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--", "tools/", "tests/e2e/", "*/tests/*.spec.ts"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(
        {
            rel
            for rel in result.stdout.splitlines()
            if rel.endswith((".py", ".ts", ".mjs", ".js"))
            and rel != "tools/tests/test_structured_parsers.py"
        }
    )


class StructuredParsersTest(unittest.TestCase):
    def test_no_new_structured_html_or_yaml_regexes_in_tools_and_browser_specs(self) -> None:
        py_hits: dict[str, list[tuple[int, str]]] = {}
        js_hits: dict[str, list[tuple[int, str]]] = {}

        for rel in _tracked_source_files():
            path = REPO_ROOT / rel
            if not path.is_file():
                continue
            src = path.read_text(encoding="utf-8")
            if rel.endswith(".py"):
                tree = ast.parse(src, filename=rel)
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr in _RE_CALL_NAMES
                    ):
                        arg_idx = 1 if node.func.attr in ("assertRegex", "assertNotRegex") else 0
                        if (
                            len(node.args) > arg_idx
                            and isinstance(node.args[arg_idx], ast.Constant)
                            and isinstance(node.args[arg_idx].value, str)
                        ):
                            pat = node.args[arg_idx].value
                            low = pat.lower()
                            if any(marker in low for marker in _HTML_TAG_MARKERS) or _YAML_STRUCTURE_RE.search(pat):
                                py_hits.setdefault(rel, []).append((node.lineno, pat))
            else:
                for tok in tokenize_js(src):
                    if tok.kind == "regex":
                        low = tok.value.lower()
                        if any(marker in low for marker in _HTML_TAG_MARKERS):
                            js_hits.setdefault(rel, []).append((tok.line, tok.value))

        actual_py_counts = {rel: len(items) for rel, items in sorted(py_hits.items())}
        actual_js_counts = {rel: len(items) for rel, items in sorted(js_hits.items())}

        self.assertEqual(
            actual_py_counts,
            ALLOWED_PYTHON_STRUCTURED_REGEXES,
            "Structured HTML/YAML regex drift in Python tools/tests (use HTMLParser/DOMParser/workflow_yaml.py "
            f"instead of regex; if an allowlisted item was retired, tighten ALLOWED_PYTHON_STRUCTURED_REGEXES): {py_hits}",
        )
        self.assertEqual(
            actual_js_counts,
            ALLOWED_JS_STRUCTURED_REGEXES,
            "Structured HTML regex drift in E2E specs (use DOMParser / Playwright locators instead of regex; "
            f"if an allowlisted item was retired, tighten ALLOWED_JS_STRUCTURED_REGEXES): {js_hits}",
        )

    def test_plant_fault_extract_importmap_survives_html_perturbations(self) -> None:
        plant_fault = _load_plant_fault_module()
        extract = plant_fault.extract_importmap

        # Standard tag
        self.assertEqual(
            extract('<html><head><script type="importmap">{"imports":{"app":"/a.js"}}</script></head></html>'),
            {"imports": {"app": "/a.js"}},
        )
        # Reordered/extra attributes, uppercase tag, single quotes, multiline opening tag, and HTML comment decoy
        perturbed = (
            '<!doctype html><html><head>'
            '<!-- <script type="importmap">{"imports":{"app":"/decoy.js"}}</script> -->'
            '<script type="application/json">{"ignored":true}</script>'
            '<SCRIPT\n  data-x="1"\n  nonce="abc123"\n  TYPE=\'importmap\'\n>'
            '{"imports":{"app":"/real.js"}}'
            "</SCRIPT></head><body></body></html>"
        )
        self.assertEqual(extract(perturbed), {"imports": {"app": "/real.js"}})

        # Missing importmap fails clearly
        with self.assertRaisesRegex(ValueError, "import map"):
            extract("<html><head><script>console.log(1)</script></head></html>")

    def test_workflow_yaml_ast_helper_survives_formatting_and_indentation_perturbations(self) -> None:
        # 2-space indentation, reordered keys, inline comments, and block-style needs list (would break 4/8-space regexes)
        perturbed_workflow = "\n".join(
            [
                "name: CI",
                "on:",
                "  pull_request:",
                "    branches:",
                "      - main",
                "jobs:",
                "  php:",
                "    steps:",
                "      - id: setup-php",
                "        uses: shivammathur/setup-php@abc",
                "        with:",
                "          ini-values: 'zend.assertions=1, assert.exception=1' # comments ok",
                "    needs:",
                "      - changes",
                "      - importmap",
                "    name: 'Kit PHP and Runtime export' # inline comment",
                "",
            ]
        )
        data = load_yaml(perturbed_workflow, file="perturbed.yml")
        self.assertEqual(data["on"]["pull_request"]["branches"], ["main"])
        jobs = workflow_jobs(perturbed_workflow, file="perturbed.yml")
        self.assertEqual(jobs["php"]["name"], "Kit PHP and Runtime export")
        self.assertEqual(jobs["php"]["needs"], ["changes", "importmap"])
        self.assertEqual(jobs["php"]["steps"][0]["with"]["ini-values"], "zend.assertions=1, assert.exception=1")

    def test_ci_changes_uses_shared_workflow_yaml_parser_not_line_scraping(self) -> None:
        src = (REPO_ROOT / "tools/ci-changes.sh").read_text(encoding="utf-8")
        self.assertIn("tools/lib/workflow_yaml.py", src)
        self.assertIn("parse_workflow_yaml", src)
        self.assertNotIn("JOB_RE", src)
        self.assertNotIn("parse_sections", src)

    def test_check_companions_template_parser_survives_quoted_gt_and_twig_comment_perturbations(self) -> None:
        from tools.check_companions import extract_html_targets, parse_template_html

        perturbed = (
            '<section id="s1" data-note="a > b">'
            '<p data-fake="x > composer require --dev minspec/uxor-companion">Intro</p>'
            '<pre data-title="cmd > run"><code>composer config allow-plugins.minspec/symple true</code></pre>'
            '<a title="guide > companions" href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Guide</a>'
            '<!-- <a href="https://example.com/commented">Hidden</a> -->'
            '{# <a href="https://example.com/twig-commented">Hidden Twig</a> #}'
            "</section>"
        )
        parsed = parse_template_html(perturbed)
        self.assertEqual(len(parsed.sections), 1)
        self.assertEqual(
            [(is_code, chunk.strip()) for is_code, chunk in parsed.sections[0]],
            [
                (False, "Intro"),
                (True, "composer config allow-plugins.minspec/symple true"),
                (False, "Guide"),
            ],
        )
        targets = extract_html_targets(perturbed)
        self.assertEqual(
            targets["relativeTargets"],
            {"{{ path('app_guide', {name: 'install'}) }}#optional-companion-packages"},
        )
        self.assertEqual(targets["urls"], set())


if __name__ == "__main__":
    unittest.main()
