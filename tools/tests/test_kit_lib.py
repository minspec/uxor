"""Unit tests for shared repository helpers in tools/lib/ (kit.py, markdown.py, companions.py).

Run: python3 -B -m unittest tools/tests/test_kit_lib.py
"""

import json
import os
from pathlib import Path
import tempfile
import unittest

from tools.lib.companions import load_companions, replace_marked_block
from tools.lib.kit import (
    dumps_strict_json,
    list_markdown_files,
    list_recipe_files,
    list_recipes,
    loads_strict_json,
    walk_files,
)
from tools.lib.markdown import (
    broken_relative_markdown_links,
    github_heading_slugs,
    scan_markdown,
    strip_inline_code,
)


class KitLibTest(unittest.TestCase):
    def _make_tree(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="kit-lib-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, content in files.items():
            full = root / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")
        return root

    def test_kit_discovery_finds_sorted_recipes_markdown_outside_ignored_dirs_and_recipe_subtrees(self) -> None:
        root = self._make_tree(
            {
                "README.md": "# Kit\n",
                "docs/GUIDE.md": "# Guide\n",
                ".github/PULL_REQUEST_TEMPLATE.md": "# PR\n",
                ".hidden/ignored.md": "# Hidden\n",
                "test-host/README.md": "# Test host\n",
                "node_modules/pkg/README.md": "# Dep\n",
                "zeta/manifest.json": "{}",
                "zeta/templates/Zeta.html.twig": "<div />\n",
                "alpha/manifest.json": "{}",
                "alpha/templates/Alpha.html.twig": "<div />\n",
                "alpha/assets/lib/util.js": "export const x = 1;\n",
                "not-a-recipe/templates/Other.html.twig": "<div />\n",
            }
        )
        # Symlinked directories and files must never be followed or returned.
        os.symlink(root / "alpha", root / "beta-link")
        os.symlink(root / "README.md", root / "docs/LINKED.md")

        self.assertEqual(list_recipes(root), ["alpha", "zeta"])
        self.assertEqual(
            list_markdown_files(root),
            [".github/PULL_REQUEST_TEMPLATE.md", "README.md", "docs/GUIDE.md"],
        )
        self.assertEqual(
            list_recipe_files(root, "templates", lambda p, _n: p.endswith(".twig")),
            [
                "alpha/templates/Alpha.html.twig",
                "zeta/templates/Zeta.html.twig",
            ],
        )
        self.assertEqual(walk_files(root, "missing/dir"), [])

    def test_markdown_helpers_scan_commonmark_fences_compute_slugs_and_catch_broken_links(self) -> None:
        prose: list[tuple[int, str]] = []
        blocks: list[tuple[int, str]] = []
        scan_markdown(
            "\n".join(
                [
                    "# Heading One",
                    "Text with `inline` code",
                    "```twig",
                    "<div />",
                    "```",
                    "```twig do-not",
                    '<div onclick="x" />',
                    "```",
                    "````markdown",
                    "## Ignored inner prose",
                    "```html",
                    "<span>nested</span>",
                    "```",
                    "````",
                ]
            ),
            on_prose_line=lambda line, num: prose.append((num, strip_inline_code(line))),
            on_code_block=lambda block: blocks.append((block["start_line"], block["text"])),
        )

        self.assertEqual(prose, [(1, "# Heading One"), (2, "Text with  code")])
        self.assertEqual(blocks, [(4, "<div />"), (12, "<span>nested</span>")])

        slugs = github_heading_slugs("# `Code` & **Title**\n## Repeat\n## Repeat\n## <Tag> Text\n")
        self.assertIn("code-title", slugs)
        self.assertIn("repeat", slugs)
        self.assertIn("repeat-1", slugs)
        self.assertIn("text", slugs)

        docs = {
            "README.md": "[ok](docs/A.md#intro) [bad-file](docs/B.md) [bad-anchor](docs/A.md#nope)\n",
            "docs/A.md": "# Intro\n",
        }
        broken = broken_relative_markdown_links(
            docs,
            file_exists=lambda p: p in docs,
            read_file=lambda p: docs.get(p, ""),
        )
        self.assertEqual(len(broken), 2)
        self.assertRegex(broken[0], r"missing target docs/B\.md")
        self.assertRegex(broken[1], r"missing anchor #nope in docs/A\.md")

    def test_companions_loader_derives_canonical_urls_and_compiles_boundary_regexes(self) -> None:
        root = self._make_tree(
            {
                "config/project/companions.json": json.dumps(
                    [
                        {
                            "packageName": "example/tool",
                            "repo": "example/tool-repo",
                            "boundaryPatterns": [r"foo\s+bar"],
                        }
                    ]
                )
            }
        )
        entries = load_companions(root)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["sourceUrl"], "https://github.com/example/tool-repo")
        self.assertEqual(entry["packagistUrl"], "https://packagist.org/packages/example/tool")
        self.assertEqual(entry["securityUrl"], "https://github.com/example/tool-repo/security/advisories/new")
        self.assertIsNotNone(entry["boundaryFields"][0].search("foo   bar"))

        self.assertEqual(
            replace_marked_block(
                "a\n<!-- x:start note -->\nold\n<!-- x:end -->\nb",
                "x",
                "<!-- x:start -->\nnew\n<!-- x:end -->",
                "f.md",
            ),
            "a\n<!-- x:start -->\nnew\n<!-- x:end -->\nb",
        )
        with self.assertRaisesRegex(ValueError, r"f\.md has no"):
            replace_marked_block("no markers", "x", "new", "f.md")

    def test_strict_json_helpers_reject_non_finite_constants(self) -> None:
        for bad in ("NaN", "Infinity", "-Infinity", '{"x": NaN}'):
            with self.assertRaises(ValueError):
                loads_strict_json(bad)
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                dumps_strict_json(bad_val)


if __name__ == "__main__":
    unittest.main()
