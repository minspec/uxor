"""The cases of tools/recipe_imports.py: a relative import in a recipe's JavaScript names a file
that the recipe or one of its recipe dependencies installs; symlinks and relative escapes are
rejected; and the kit's own recipes pass.

Run: python3 -B -m unittest tools/tests/test_recipe_imports.py
"""

from pathlib import Path
import tempfile
import unittest

from tools.lib.kit import REPO_ROOT
from tools.recipe_imports import check_recipe_imports, dynamic_imports, load_kit, relative_imports


def _controller(spec: str) -> str:
    return f"import {{ Controller }} from '@hotwired/stimulus';\nimport {{ position }} from '{spec}';\n"


SHARED = {"recipes": [], "files": {"assets/lib/shared.js": "export function position() {}\n"}}


class RecipeImportsTest(unittest.TestCase):
    def test_relative_imports_static_bare_reexported_and_dynamic_ignore_packages_and_comments(self) -> None:
        source = "\n".join(
            [
                "import { Controller } from '@hotwired/stimulus';",
                "import { a, b } from './a.js';",
                "import '../side-effect.js';",
                "export * from './b.js';",
                'export { c } from "./c.js";',
                "const d = await import('./d.js');",
                "// import { e } from './e.js';",
                "/* import { f } from './f.js'; */",
            ]
        )
        self.assertEqual(
            relative_imports(source),
            ["./a.js", "../side-effect.js", "./b.js", "./c.js", "./d.js"],
        )

    def test_relative_imports_handles_multiline_regexes_strings_trailing_comments_and_fails_closed(self) -> None:
        source = "\n".join(
            [
                "import",
                "  { a, b }",
                "  from './shared.js'; // import './trailing-comment.js';",
                "export * as ns from './ns.js';",
                "const s = \"import './in-string.js'\";",
                "const r = /import '.\\/in-regex.js'/g;",
                "obj.import('./method-not-import.js');",
            ]
        )
        self.assertEqual(relative_imports(source), ["./shared.js", "./ns.js"])

        broken = check_recipe_imports(
            {
                "menu": {
                    "recipes": [],
                    "files": {"assets/controllers/broken.js": "const s = 'unterminated"},
                }
            }
        )
        self.assertEqual(len(broken), 1)
        self.assertIn("could not be parsed as JavaScript", broken[0])

    def test_import_of_file_installed_by_recipe_itself_passes(self) -> None:
        self.assertEqual(
            check_recipe_imports(
                {
                    "menu": {
                        "recipes": [],
                        "files": {
                            "assets/controllers/menu_controller.js": _controller("./helper.js"),
                            "assets/controllers/helper.js": "",
                        },
                    }
                }
            ),
            [],
        )

    def test_import_of_file_installed_by_recipe_dependency_passes_at_any_depth(self) -> None:
        self.assertEqual(
            check_recipe_imports(
                {
                    "shared": SHARED,
                    "menu": {
                        "recipes": ["shared"],
                        "files": {"assets/controllers/menu_controller.js": _controller("../lib/shared.js")},
                    },
                    "picker": {
                        "recipes": ["menu"],
                        "files": {"assets/controllers/picker_controller.js": _controller("../lib/shared.js")},
                    },
                }
            ),
            [],
        )

    def test_import_of_uninstalled_file_fails_naming_recipe_file_and_app_path(self) -> None:
        self.assertEqual(
            check_recipe_imports(
                {
                    "shared": SHARED,
                    "menu": {
                        "recipes": [],
                        "files": {"assets/controllers/menu_controller.js": _controller("../lib/shared.js")},
                    },
                }
            ),
            [
                'menu: assets/controllers/menu_controller.js imports "../lib/shared.js" (assets/lib/shared.js), '
                "which neither menu nor its recipe dependencies install: add the recipe that copies it to "
                "dependencies.recipe in its manifest.json."
            ],
        )

    def test_path_resolving_elsewhere_in_app_fails_whatever_its_filename(self) -> None:
        problems = check_recipe_imports(
            {
                "shared": SHARED,
                "menu": {
                    "recipes": ["shared"],
                    "files": {"assets/controllers/menu_controller.js": _controller("./shared.js")},
                },
            }
        )
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"\(assets/controllers/shared\.js\)")

    def test_relative_import_escaping_app_root_fails(self) -> None:
        problems = check_recipe_imports(
            {
                "menu": {
                    "recipes": [],
                    "files": {
                        "assets/controllers/menu_controller.js": _controller("../../../outside.js"),
                        "../outside.js": "export function position() {}\n",
                    },
                }
            }
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("../outside.js", problems[0])

    def test_load_kit_rejects_symlinks_and_escaping_copy_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-recipe-imports-") as tmp:
            root = Path(tmp)
            outside = root / "outside.js"
            outside.write_text("export const x = 1;\n", encoding="utf-8")

            # 1. Symlink inside copy-files directory is rejected
            recipe_dir = root / "menu"
            ctrl_dir = recipe_dir / "assets/controllers"
            ctrl_dir.mkdir(parents=True)
            (recipe_dir / "manifest.json").write_text(
                '{"copy-files": {"assets/": "assets/"}}\n', encoding="utf-8"
            )
            (ctrl_dir / "link.js").symlink_to(outside)
            with self.assertRaisesRegex(ValueError, r"symlink is not allowed"):
                load_kit(root)
            (ctrl_dir / "link.js").unlink()

            # 2. Escaping source path in copy-files is rejected
            (recipe_dir / "manifest.json").write_text(
                '{"copy-files": {"../outside/": "assets/"}}\n', encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, r"escapes recipe root"):
                load_kit(root)

    def test_decodes_js_unicode_escapes_and_rejects_dynamic_imports(self) -> None:
        self.assertEqual(
            relative_imports(
                "import { a } from '../lib/uxor-\\u0064ialog.js';\n"
                "import { b } from '../lib/uxor-\\u{64}ialog.js';\n"
                "import { c } from '../lib/uxor-\\x64ialog.js';\n"
            ),
            ["../lib/uxor-dialog.js", "../lib/uxor-dialog.js", "../lib/uxor-dialog.js"],
        )
        undeclared = check_recipe_imports(
            {
                "dialog": {"recipes": [], "files": {"assets/lib/uxor-dialog.js": "export {};\n"}},
                "modal": {
                    "recipes": [],
                    "files": {"assets/controllers/m_controller.js": "import '../lib/uxor-\\u0064ialog.js';\n"},
                },
            }
        )
        self.assertEqual(len(undeclared), 1)
        self.assertIn("assets/lib/uxor-dialog.js", undeclared[0])

        declared = check_recipe_imports(
            {
                "dialog": {"recipes": [], "files": {"assets/lib/uxor-dialog.js": "export {};\n"}},
                "modal": {
                    "recipes": ["dialog"],
                    "files": {"assets/controllers/m_controller.js": "import '../lib/uxor-\\u0064ialog.js';\n"},
                },
            }
        )
        self.assertEqual(declared, [])

        dynamic = check_recipe_imports(
            {
                "modal": {
                    "recipes": [],
                    "files": {
                        "assets/controllers/m_controller.js": (
                            "const m1 = await import('../lib/' + name);\n"
                            "const m2 = await import(`../lib/${name}.js`);\n"
                            "const m3 = await import(cond ? './a.js' : './b.js');\n"
                        )
                    },
                },
            }
        )
        self.assertEqual(len(dynamic), 3)
        self.assertIn("non-literal dynamic import('../lib/' + name)", dynamic[0])
        self.assertIn("non-literal dynamic import(`../lib/${name}.js`)", dynamic[1])
        self.assertIn("non-literal dynamic import(cond ? './a.js' : './b.js')", dynamic[2])
        self.assertEqual(
            dynamic_imports(
                "import(`./${name}.js`);\n"
                "import('./' + name);\n"
                "import(cond ? './a.js' : './b.js');\n"
            ),
            ["`./${name}.js`", "'./' + name", "cond ? './a.js' : './b.js'"],
        )

    def test_rejects_imports_hidden_behind_class_expression_division_or_arrow_asi(self) -> None:
        hidden = check_recipe_imports(
            {
                "modal": {
                    "recipes": [],
                    "files": {
                        "assets/controllers/m_controller.js": (
                            "const C = class Foo extends Bar {} / import('./secret.js') / 2;\n"
                            "const run = () => {\n"
                            "  import('./arrow.js')\n"
                            "  {}\n"
                            "};\n"
                        )
                    },
                },
            }
        )
        self.assertEqual(len(hidden), 2)
        self.assertIn("./secret.js", hidden[0])
        self.assertIn("./arrow.js", hidden[1])

    def test_kit_recipes_import_only_what_they_install(self) -> None:
        kit = load_kit(REPO_ROOT)
        self.assertTrue(
            kit["dropdown"]["files"].get("assets/controllers/uxor_dropdown_controller.js"),
            "load_kit reads the recipes at their path in the app",
        )
        self.assertEqual(check_recipe_imports(kit), [])


if __name__ == "__main__":
    unittest.main()
