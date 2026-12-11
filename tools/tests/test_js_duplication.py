"""The cases of tools/js_duplication.py: a run of tokens found in two places is a copy, comments
and spacing aside; a name a shared module exports is not declared again; and the kit's recipes
stay within the budget.

Run: python3 -B -m unittest tools/tests/test_js_duplication.py
"""

import unittest

from tools.js_duplication import (
    BUDGET,
    check_kit,
    check_scripts,
    find_copies,
    find_redeclared,
    load_recipe_scripts,
    tokenize,
)
from tools.lib.kit import REPO_ROOT

# A function of about fifty tokens, laid out two ways.
MARKING = """
function mark(links) {
    const path = window.location.pathname;
    links.forEach((link) => {
        const isCurrent = new URL(link.href, window.location.href).pathname === path;
        isCurrent ? link.setAttribute('aria-current', 'page') : link.removeAttribute('aria-current');
    });
}
"""

MARKING_REFORMATTED = """// the same code, other comments and spacing
function mark(links) { const path = window.location.pathname; /* the URL's */
    links.forEach((link) => { const isCurrent = new URL(link.href, window.location.href).pathname === path;
        isCurrent ? link.setAttribute('aria-current', 'page') : link.removeAttribute('aria-current'); }); }
"""


class JsDuplicationTest(unittest.TestCase):
    def test_tokens_leave_comments_and_spacing_out_and_keep_strings_and_regexes_whole(self) -> None:
        tokens = tokenize(
            "// a comment\n"
            "const a = '// not a comment'; /* b */\n"
            "const re = /\"[^\"]*\"|'/g; const half = a / 2;\n"
        )
        self.assertEqual(
            [token["value"] for token in tokens],
            [
                "const",
                "a",
                "=",
                "'// not a comment'",
                ";",
                "const",
                "re",
                "=",
                '/"[^"]*"|\'/g',
                ";",
                "const",
                "half",
                "=",
                "a",
                "/",
                "2",
                ";",
            ],
        )
        self.assertEqual(list(dict.fromkeys(token["line"] for token in tokens)), [2, 3])

    def test_same_run_of_tokens_in_two_files_is_a_copy_and_each_place_counts_its_lines(self) -> None:
        result = find_copies(
            {"a/assets/a.js": MARKING, "b/assets/b.js": MARKING_REFORMATTED},
            min_tokens=40,
        )
        self.assertEqual(
            result["copies"],
            [
                {"file": "a/assets/a.js", "from": 2, "to": 8, "also_in": ["b/assets/b.js"]},
                {"file": "b/assets/b.js", "from": 2, "to": 4, "also_in": ["a/assets/a.js"]},
            ],
        )
        self.assertEqual(result["lines"], 7 + 3)

    def test_copy_inside_one_file_counts_while_shorter_or_single_run_does_not(self) -> None:
        in_one_file = find_copies(
            {"a/assets/a.js": MARKING + MARKING.replace("mark(", "markAgain(", 1)},
            min_tokens=40,
        )
        self.assertEqual(in_one_file["lines"], 7 + 7)
        self.assertEqual(in_one_file["copies"][0]["also_in"], ["a/assets/a.js"])
        self.assertEqual(
            find_copies({"a/assets/a.js": MARKING, "b/assets/b.js": MARKING}, min_tokens=200),
            {"lines": 0, "copies": []},
        )
        self.assertEqual(
            find_copies({"a/assets/a.js": MARKING, "b/assets/b.js": "export const b = 1;\n"}, min_tokens=40),
            {"lines": 0, "copies": []},
        )

    def test_declaring_shared_exported_name_fails_while_import_method_and_comment_pass(self) -> None:
        shared = {"turbo/assets/lib/turbo.js": "export function isPromotedFrameCache() {}\nexport const KEPT = 1;\n"}
        files = {
            **shared,
            "modal/assets/controllers/modal_controller.js": (
                "import { isPromotedFrameCache } from '../lib/turbo.js';\n"
                "// function isPromotedFrameCache() is shared\n"
                "class A { KEPT() {} }\n"
            ),
            "popover/assets/controllers/popover_controller.js": (
                'import x from "y";\n\nfunction isPromotedFrameCache() {\n    return false;\n}\n'
            ),
            "toast/assets/controllers/toast_controller.js": "const KEPT = 2;\n",
        }
        self.assertEqual(
            find_redeclared(files, shared),
            [
                "popover/assets/controllers/popover_controller.js:3 declares isPromotedFrameCache, "
                "which turbo/assets/lib/turbo.js exports: import it from there instead of keeping a copy.",
                "toast/assets/controllers/toast_controller.js:1 declares KEPT, "
                "which turbo/assets/lib/turbo.js exports: import it from there instead of keeping a copy.",
            ],
        )

        # Strings, block comments, and regexes do not falsely trigger redeclaration findings.
        decoys = {
            **shared,
            "safe/assets/controllers/safe_controller.js": (
                "/* const KEPT = 1; function isPromotedFrameCache() {} */\n"
                "const msg = 'const KEPT = 2;';\n"
                "const re = /function isPromotedFrameCache\\(/;\n"
            ),
        }
        self.assertEqual(find_redeclared(decoys, shared), [])

    def test_kit_recipes_are_within_budget_and_declare_no_shared_name_again(self) -> None:
        result = check_kit(REPO_ROOT)
        self.assertEqual(result["problems"], [])
        self.assertLessEqual(result["lines"], BUDGET)

    def test_copy_of_shared_module_code_pasted_into_recipe_fails_the_kit(self) -> None:
        scripts = load_recipe_scripts(REPO_ROOT)
        module = scripts["files"].get("navigation/assets/lib/uxor-navigation.js")
        self.assertTrue(module, "load_recipe_scripts reads the shared modules")
        assert module is not None
        start = module.index("    const path")
        end = module.index("\n}\n", module.index("export function markCurrentLinks"))
        body = module[start:end]
        scripts["files"]["sidebar/assets/controllers/uxor_sidebar_controller.js"] += (
            f"\nfunction marking(links) {{\n{body}\n}}\n"
        )
        result = check_scripts(scripts)
        self.assertEqual(len(result["problems"]), 1)
        self.assertRegex(result["problems"][0], r"duplicated lines in the recipes' JavaScript, over the budget of \d+")


if __name__ == "__main__":
    unittest.main()
