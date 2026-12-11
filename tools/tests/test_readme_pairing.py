"""The cases of tools/readme_pairing.py: waiver trailers, public-surface extractors, pairing logic,
and the script itself in scratch repositories with a dev branch and its origin/dev, as CI's Changes
job computes the range.

Run: python3 -I -B -m unittest tools/tests/test_readme_pairing.py
"""

from collections.abc import Callable, Mapping
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from typing import Any

from tools.lib.kit import loads_strict_json, read_utf8
from tools.readme_pairing import (
    extract_controller_surface,
    extract_module_exports_surface,
    extract_php_surface,
    extract_twig_surface,
    pairing,
    parse_waivers,
    public_surface_reasons,
    recipe_code,
    waiver_lines,
)

SCRIPT = Path(__file__).resolve().parent.parent / "readme_pairing.py"
PHP_SURFACE_SCRIPT = Path(__file__).resolve().parent.parent / "php-surface.php"
RECIPES: frozenset[str] = frozenset({"alert", "modal"})


def _commit(message: str, sha: str = "a" * 40) -> dict[str, str]:
    return {"sha": sha, "message": message}


BASE_ALERT_TWIG = "\n".join(
    [
        "{%- props",
        "    ## 'brand'|'danger' Variant.",
        "    variant = 'brand'",
        "-%}",
        "{%- set attributes = attributes|uxor_safe_attributes -%}",
        '<div data-controller="uxor-alert" data-uxor-alert-target="alert" {{ attributes.defaults({ class: "p-4" }) }}>',
        "    {% block content %}{% endblock %}",
        "</div>",
        "",
    ]
)

BASE_ALERT_JS = "\n".join(
    [
        "import { Controller } from '@hotwired/stimulus';",
        "export default class extends Controller {",
        "    static targets = ['alert'];",
        "    static values = { open: Boolean };",
        "    close() {",
        "        this.dispatch('close');",
        "        this.#hide();",
        "    }",
        "    #hide() { this.element.hidden = true; }",
        "}",
        "",
    ]
)

BASE_MODAL_TWIG = "\n".join(
    [
        "{%- props",
        "    ## boolean Open on load.",
        "    open = false",
        "-%}",
        '<dialog data-controller="uxor-modal">{% block body %}{% endblock %}</dialog>',
        "",
    ]
)


class ReadmePairingTest(unittest.TestCase):
    def _repository(self) -> tuple[Path, Callable[..., str], Callable[[str, Mapping[str, str]], None]]:
        tmp = tempfile.TemporaryDirectory(prefix="readme-pairing-")
        self.addCleanup(tmp.cleanup)
        repo_dir = Path(tmp.name)

        def _git(*args: str) -> str:
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                cwd=repo_dir,
                capture_output=True,
                text=True,
                check=True,
            ).stdout

        def _write(rel: str, body: str) -> None:
            target = repo_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

        _git("init", "-q", "-b", "dev")
        _write("alert/manifest.json", "{}\n")
        _write("alert/README.md", "# alert\n")
        _write("alert/templates/alert.html.twig", BASE_ALERT_TWIG)
        _write("alert/assets/controllers/uxor_alert_controller.js", BASE_ALERT_JS)
        _write("alert/assets/styles/uxor-alert.css", ".uxor-alert { padding: 1rem; }\n")

        _write("modal/manifest.json", "{}\n")
        _write("modal/README.md", "# modal\n")
        _write("modal/templates/modal.html.twig", BASE_MODAL_TWIG)

        _git("add", "-A")
        _git("commit", "-qm", "base")
        _git("update-ref", "refs/remotes/origin/dev", "dev")
        _git("checkout", "-qb", "feature")

        def _change(message: str, files: Mapping[str, str]) -> None:
            for path, body in files.items():
                _write(path, body)
            _git("add", "-A")
            _git("commit", "-qm", message)

        return repo_dir, _git, _change

    def _run(
        self,
        repo_dir: Path,
        args: list[str] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        summary_file = repo_dir / ".git" / "step-summary.md"
        child_env = {k: v for k, v in os.environ.items() if k not in ("EVENT", "REF")}
        child_env["GITHUB_STEP_SUMMARY"] = str(summary_file)
        if env:
            child_env.update(env)
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), *(args or [])],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            env=child_env,
            check=False,
        )
        markdown = read_utf8(summary_file) if summary_file.exists() else ""
        return {"status": result.returncode, "out": result.stdout + result.stderr, "markdown": markdown}

    def test_waiver_is_a_docs_waiver_line_of_the_last_paragraph(self) -> None:
        self.assertEqual(
            waiver_lines("fix(alert): x\n\nWhy.\n\nDocs-waiver: alert only a class order\nOther: y\n"),
            ["alert only a class order"],
        )
        self.assertEqual(waiver_lines("fix(alert): x\n\nDocs-waiver: alert in the body\n\nRefs: #1\n"), [])
        self.assertEqual(waiver_lines("fix(alert): x\n\ndocs-waiver:   alert  spaced  \n"), ["alert  spaced"])

    def test_waiver_needs_a_recipe_that_exists_and_a_reason(self) -> None:
        parsed = parse_waivers(
            [
                _commit("a\n\nDocs-waiver: alert a reason"),
                _commit("b\n\nDocs-waiver: alert"),
                _commit("c\n\nDocs-waiver: alert   "),
                _commit("d\n\nDocs-waiver:"),
                _commit("e\n\nDocs-waiver: alret typo"),
            ],
            RECIPES,
        )
        self.assertEqual(parsed["waivers"], [{"sha": "a" * 40, "recipe": "alert", "reason": "a reason"}])
        self.assertEqual(
            parsed["problems"],
            [
                'Docs-waiver in aaaaaaa: alert has no reason; write "Docs-waiver: alert <why its README needs no change>".',
                'Docs-waiver in aaaaaaa: alert has no reason; write "Docs-waiver: alert <why its README needs no change>".',
                'Docs-waiver in aaaaaaa: no recipe and no reason; write "Docs-waiver: <recipe> <reason>".',
                'Docs-waiver in aaaaaaa: "alret" is not a recipe (a top-level directory with a manifest.json).',
            ],
        )

    def test_recipe_code_is_every_file_under_it_but_readme_and_tests(self) -> None:
        self.assertEqual(recipe_code("alert/templates/components/Alert.html.twig", RECIPES), "alert")
        self.assertEqual(recipe_code("alert/manifest.json", RECIPES), "alert")
        self.assertEqual(recipe_code("alert/assets/README.md", RECIPES), "alert")
        self.assertIsNone(recipe_code("alert/README.md", RECIPES))
        self.assertIsNone(recipe_code("alert/tests/alert.spec.ts", RECIPES))
        self.assertIsNone(recipe_code("docs/NOTES.md", RECIPES))
        self.assertIsNone(recipe_code("kit.css", RECIPES))

    def test_legacy_path_only_pairing_code_without_readme_fails_with_readme_or_waiver_passes(self) -> None:
        code = ["alert/templates/A.html.twig", "modal/templates/M.html.twig"]
        failed = pairing(code, RECIPES, [])
        self.assertEqual(
            failed["problems"],
            [
                "alert: alert/templates/A.html.twig changed, alert/README.md did not.",
                "modal: modal/templates/M.html.twig changed, modal/README.md did not.",
            ],
        )
        passed = pairing([*code, "alert/README.md"], RECIPES, [_commit("x\n\nDocs-waiver: modal markup only, same API")])
        self.assertEqual(passed["problems"], [])
        self.assertEqual(passed["paired"], ["alert"])
        self.assertEqual(passed["waived"], [{"sha": "a" * 40, "recipe": "modal", "reason": "markup only, same API"}])
        self.assertEqual(len(pairing(["alert/tests/x.spec.ts", "alert/README.md"], RECIPES, [])["changed"]), 0)

    def test_waiver_for_another_recipe_does_not_cover_this_one_and_is_reported_unused(self) -> None:
        result = pairing(["alert/templates/A.html.twig"], RECIPES, [_commit("x\n\nDocs-waiver: modal a reason")])
        self.assertEqual(result["problems"], ["alert: alert/templates/A.html.twig changed, alert/README.md did not."])
        self.assertEqual([w["recipe"] for w in result["unused"]], ["modal"])

    def test_waiver_without_a_reason_fails_even_where_the_readme_changed(self) -> None:
        result = pairing(["alert/templates/A.html.twig", "alert/README.md"], RECIPES, [_commit("x\n\nDocs-waiver: alert")])
        self.assertEqual(len(result["problems"]), 1)
        self.assertRegex(result["problems"][0], r"alert has no reason")

    # --- public-surface extractors (pure logic) ---

    def test_twig_surface_detects_props_blocks_data_controller_uxor_attrs_and_safe_filters_ignoring_styling(self) -> None:
        base_twig = "\n".join(
            [
                "{%- props",
                "    ## 'brand'|'danger' Visual variant.",
                "    variant = 'brand',",
                "    ## string|null Optional link.",
                "    href = null",
                "-%}",
                "{%- set attributes = attributes|uxor_safe_attributes -%}",
                "{%- set _href = href|uxor_safe_url -%}",
                "<div data-uxor-alert-target=\"alert\" {{ attributes.defaults({ class: \"p-4\", 'data-controller': 'uxor-alert' }) }}>",
                "    {% block content %}{% endblock %}",
                "</div>",
            ]
        )

        styling_only = (
            base_twig.replace('class: "p-4"', 'class: "p-6 text-sm"')
            .replace("<div ", "<section ")
            .replace("</div>", "</section>")
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "alert/templates/components/Alert.html.twig", "status": "M", "before": base_twig, "after": styling_only}
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": base_twig,
                    "after": base_twig.replace("variant = 'brand',", "variant = 'danger',"),
                }
            ),
            ["props"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": base_twig,
                    "after": base_twig.replace("{% block content %}", "{% block body %}"),
                }
            ),
            ["blocks"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": base_twig,
                    "after": base_twig.replace("'uxor-alert'", "'uxor-alert uxor-ephemeral'"),
                }
            ),
            ["data-controller"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": base_twig,
                    "after": base_twig.replace(
                        'data-uxor-alert-target="alert"',
                        'data-uxor-alert-target="panel" data-uxor-alert-dismiss-value="true"',
                    ),
                }
            ),
            ["data-uxor-* attributes"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": base_twig,
                    "after": base_twig.replace("href|uxor_safe_url", "href|uxor_safe_url('same_origin', null)"),
                }
            ),
            ["uxor_safe_* contract"],
        )

        self.assertEqual(extract_twig_surface(base_twig)["blocks"], ["content"])

    def test_stimulus_controller_surface_detects_static_fields_and_custom_events_ignoring_private_helpers(self) -> None:
        base_js = "\n".join(
            [
                "import { Controller } from '@hotwired/stimulus';",
                "export default class extends Controller {",
                "    static targets = ['panel'];",
                "    static values = {",
                "        open: { type: Boolean, default: false },",
                "    };",
                "    static outlets = ['modal'];",
                "    static classes = ['active'];",
                "    connect() { this.#sync(); }",
                "    toggle() {",
                "        this.dispatch('toggle', { detail: { open: this.openValue } });",
                "        window.dispatchEvent(new CustomEvent('uxor-alert:toggled'));",
                "    }",
                "    #sync() { return true; }",
                "}",
            ]
        )

        internal_fix = base_js.replace("this.#sync();", "this.#sync(); this.#cleanup();").replace(
            "#sync() { return true; }", "#sync() { return false; }\n    #cleanup() { /* fix */ }"
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "alert/assets/controllers/uxor_alert_controller.js", "status": "M", "before": base_js, "after": internal_fix}
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace(
                        "open: { type: Boolean, default: false },",
                        "open: { type: Boolean, default: true },\n        delay: Number,",
                    ),
                }
            ),
            ["static values"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace("['panel']", "['panel', 'close']"),
                }
            ),
            ["static targets"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace("['modal']", "['drawer']"),
                }
            ),
            ["static outlets"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace("['active']", "['open']"),
                }
            ),
            ["static classes"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace("this.dispatch('toggle'", "this.dispatch('dismiss'"),
                }
            ),
            ["custom events"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_js,
                    "after": base_js.replace("new CustomEvent('uxor-alert:toggled')", "new CustomEvent('uxor-alert:closed')"),
                }
            ),
            ["custom events"],
        )

        self.assertEqual(extract_controller_surface(base_js)["events"], ["custom:'uxor-alert:toggled'", "dispatch:'toggle'"])

        nested_with_comments = "\n".join(
            [
                "import { Controller } from '@hotwired/stimulus';",
                "export default class extends Controller {",
                "    static values = {",
                "        /* comment inside nested object */",
                "        opts: { type: Object, default: {} },",
                "    };",
                "}",
            ]
        )
        self.assertEqual(
            extract_controller_surface(nested_with_comments)["values"],
            ["{ opts: { type: Object, default: { } } }"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": nested_with_comments,
                    "after": nested_with_comments.replace("/* comment inside nested object */\n        ", ""),
                }
            ),
            [],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": nested_with_comments,
                    "after": nested_with_comments.replace("default: {}", "default: { mode: 'fast' }"),
                }
            ),
            ["static values"],
        )

    def test_shared_js_module_surface_detects_export_changes_ignoring_internal_body_and_private_methods(self) -> None:
        base_lib = "\n".join(
            [
                "export const DIALOG_CLOSING_ATTR = 'data-closing';",
                "export function openDialog(el) { return el; }",
                "export class DialogController {",
                "    #bind() {}",
                "}",
            ]
        )

        internal_only = base_lib.replace("return el;", "if (!el) return null; return el;").replace(
            "#bind() {}", "#bind() { /* fixed */ }"
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "dialog/assets/lib/uxor-dialog.js", "status": "M", "before": base_lib, "after": internal_only}
            ),
            [],
        )

        added_export = f"{base_lib}\nexport function closeDialog(el) {{ return el; }}\n"
        self.assertEqual(
            public_surface_reasons(
                {"path": "dialog/assets/lib/uxor-dialog.js", "status": "M", "before": base_lib, "after": added_export}
            ),
            ["module exports"],
        )
        self.assertEqual(len(extract_module_exports_surface(base_lib)["exports"]), 3)

    def test_php_surface_detects_public_signatures_component_attributes_and_twig_registrations(self) -> None:
        base_php = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\DataTableLive;",
                '/** Example: #[AsLiveComponent("Demo")] */',
                '#[AsLiveComponent("OrdersTable")]',
                "class OrdersTable {",
                "    public const MAX = 100;",
                "    #[LiveProp(writable: true)]",
                "    public int $page = 1;",
                "    private int $cache = 0;",
                "    #[LiveAction]",
                "    public function sortBy(string $col): void {",
                "        $this->cache++;",
                "    }",
                "    public function getFilters(): array {",
                "        return [new TwigFilter('uxor_fmt', self::fmt(...))];",
                "    }",
                "    private function helper(): int { return 1; }",
                "}",
            ]
        )

        internal_only = (
            base_php.replace('Example: #[AsLiveComponent("Demo")]', 'Example: #[AsLiveComponent("Other")]')
            .replace("$this->cache++;", "$this->cache += 2;")
            .replace("private function helper(): int { return 1; }", "private function helper(int $x): int { return $x; }")
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php", "status": "M", "before": base_php, "after": internal_only}
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php",
                    "status": "M",
                    "before": base_php,
                    "after": base_php.replace(
                        "public function sortBy(string $col): void",
                        'public function sortBy(string $col, string $dir = "asc"): void',
                    ),
                }
            ),
            ["public PHP signature"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php",
                    "status": "M",
                    "before": base_php,
                    "after": base_php.replace("public const MAX = 100;", "public const MAX = 200;"),
                }
            ),
            ["public PHP signature"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php",
                    "status": "M",
                    "before": base_php,
                    "after": base_php.replace("#[LiveProp(writable: true)]", "#[LiveProp(writable: true, url: true)]"),
                }
            ),
            ["PHP attributes"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php",
                    "status": "M",
                    "before": base_php,
                    "after": base_php.replace('#[AsLiveComponent("OrdersTable")]', '#[AsTwigComponent("OrdersTable")]'),
                }
            ),
            ["PHP attributes"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "data-table-live/src/UXor/DataTableLive/OrdersTable.php",
                    "status": "M",
                    "before": base_php,
                    "after": base_php.replace("new TwigFilter('uxor_fmt'", "new TwigFilter('uxor_format'"),
                }
            ),
            ["Twig registration"],
        )

        self.assertEqual(extract_php_surface(base_php)["twigRegistrations"], ["TwigFilter:uxor_fmt"])

    def test_php_surface_ignores_comments_docblocks_strings_heredocs_and_private_edits(self) -> None:
        clean_php = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\Sample;",
                "class Sample {",
                "    public function greet(string $name): string {",
                "        return 'hello ' . $name;",
                "    }",
                "    private function helper(): int {",
                "        return 1;",
                "    }",
                "}",
            ]
        )

        with_decoys = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\Sample;",
                "// public function fake(): void {}",
                '/* #[LiveProp] public string $fake = "x"; */',
                "/**",
                ' * #[AsLiveComponent("Fake")]',
                ' * new TwigFilter("docblock_fake", self::x(...))',
                " */",
                "class Sample {",
                "    // public const FAKE_CONST = 1;",
                "    /* #[LiveProp] public string $fake; */",
                "    public function greet(string $name): string {",
                "        $a = 'public function notReal()';",
                '        $b = "new TwigFilter(\'string_fake\')";',
                "        $c = <<<'PHP'",
                "            #[LiveProp(writable: true)]",
                '            public string $heredocFake = "nope";',
                "            new TwigFunction('heredoc_fn', fn () => null);",
                "        PHP;",
                "        // Internal implementation fix with interpolated brace {$name}",
                '        $d = "hi {$name}";',
                "        return $a . $b . $c . $d;",
                "    }",
                "    private function helper(int $extra = 0): int {",
                "        return 42 + $extra;",
                "    }",
                "}",
            ]
        )

        surface_clean = extract_php_surface(clean_php)
        surface_decoys = extract_php_surface(with_decoys)
        self.assertEqual(surface_decoys, surface_clean)
        self.assertEqual(
            surface_decoys,
            {
                "declarations": ["class App\\UXor\\Sample\\Sample"],
                "attributes": [],
                "publicSignatures": ["App\\UXor\\Sample\\Sample::public function greet(string $name): string"],
                "twigRegistrations": [],
            },
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "sample/src/UXor/Sample/Sample.php", "status": "M", "before": clean_php, "after": with_decoys}
            ),
            [],
        )

    def test_php_surface_catches_multiline_live_prop_twig_registrations_declarations_and_promoted_properties(self) -> None:
        before_php = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\Sample;",
                "use Twig\\TwigFilter;",
                "use Twig\\TwigFunction;",
                "use Twig\\TwigTest;",
                "final class SampleExtension {",
                "    private function __construct(",
                "        public readonly string $key,",
                "    ) {}",
                "    #[LiveProp(",
                "        writable: true,",
                "    )]",
                "    public string $value = '';",
                "    public function getFilters(): array {",
                "        return [",
                "            new TwigFilter(",
                "                'uxor_foo',",
                "                self::foo(...),",
                "            ),",
                "            new \\Twig\\TwigFunction(",
                "                name: 'uxor_fn',",
                "                callable: self::foo(...),",
                "            ),",
                "            new TwigTest(",
                "                'uxor_is_valid',",
                "                self::isValid(...),",
                "            ),",
                "        ];",
                "    }",
                "}",
            ]
        )

        single_line_rewrap = before_php.replace(
            "#[LiveProp(\n        writable: true,\n    )]", "#[LiveProp(writable: true)]"
        ).replace(
            "new TwigFilter(\n                'uxor_foo',\n                self::foo(...),\n            )",
            "new TwigFilter('uxor_foo', self::foo(...))",
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "sample/src/UXor/Sample/SampleExtension.php", "status": "M", "before": before_php, "after": single_line_rewrap}
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/SampleExtension.php",
                    "status": "M",
                    "before": before_php,
                    "after": before_php.replace("writable: true,", "writable: false,"),
                }
            ),
            ["PHP attributes"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/SampleExtension.php",
                    "status": "M",
                    "before": before_php,
                    "after": before_php.replace("'uxor_foo',", "'uxor_bar',"),
                }
            ),
            ["Twig registration"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/SampleExtension.php",
                    "status": "M",
                    "before": before_php,
                    "after": before_php.replace("public readonly string $key,", "public readonly string $id,"),
                }
            ),
            ["public PHP signature"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/SampleExtension.php",
                    "status": "M",
                    "before": before_php,
                    "after": before_php.replace(
                        "final class SampleExtension", "final class SampleExtension implements \\Stringable"
                    ),
                }
            ),
            ["public PHP signature"],
        )

        tmp = tempfile.TemporaryDirectory(prefix="php-surface-")
        self.addCleanup(tmp.cleanup)
        file_path = Path(tmp.name) / "SampleExtension.php"
        file_path.write_text(before_php, encoding="utf-8")
        from_file = loads_strict_json(
            subprocess.run(
                ["php", str(PHP_SURFACE_SCRIPT), str(file_path)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        self.assertEqual(from_file, extract_php_surface(before_php))
        self.assertEqual(
            from_file["twigRegistrations"],
            ["TwigFilter:uxor_foo", "TwigFunction:uxor_fn", "TwigTest:uxor_is_valid"],
        )
        self.assertIn("#[LiveProp(writable: true)] @ App\\UXor\\Sample\\SampleExtension::$value", from_file["attributes"])
        self.assertIn("App\\UXor\\Sample\\SampleExtension::public readonly string $key", from_file["publicSignatures"])

    def test_php_surface_qualifies_namespaces_and_handles_implicit_public_methods_and_constants(self) -> None:
        simple_ns = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\V1;",
                "interface Contract {",
                "    const VERSION = 1;",
                "    function handle(string $id): void;",
                "}",
                "function helper(int $x): int { return $x; }",
                "const FLAG = true;",
            ]
        )

        renamed_ns = simple_ns.replace("namespace App\\UXor\\V1;", "namespace App\\UXor\\V2;")
        self.assertEqual(
            public_surface_reasons(
                {"path": "sample/src/UXor/Sample/Contract.php", "status": "M", "before": simple_ns, "after": renamed_ns}
            ),
            ["public PHP signature"],
        )

        explicit_public = simple_ns.replace("const VERSION = 1;", "public const VERSION = 1;").replace(
            "function handle(string $id): void;", "public function handle(string $id): void;"
        )
        self.assertEqual(extract_php_surface(simple_ns), extract_php_surface(explicit_public))

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/Contract.php",
                    "status": "M",
                    "before": simple_ns,
                    "after": simple_ns.replace(
                        "function handle(string $id): void;", "function handle(string $id, bool $strict = false): void;"
                    ),
                }
            ),
            ["public PHP signature"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/Contract.php",
                    "status": "M",
                    "before": simple_ns,
                    "after": simple_ns.replace("const VERSION = 1;", "const VERSION = 2;"),
                }
            ),
            ["public PHP signature"],
        )

        braced = "\n".join(
            [
                "<?php",
                "namespace App\\Alpha {",
                "    class Item { function run(): void {} }",
                "    function fnA(): void {}",
                "    const C = 1;",
                "}",
                "namespace {",
                "    function globalHelper(): void {}",
                "}",
            ]
        )
        braced_surface = extract_php_surface(braced)
        self.assertEqual(braced_surface["declarations"], ["class App\\Alpha\\Item"])
        self.assertEqual(
            braced_surface["publicSignatures"],
            [
                "App\\Alpha\\Item::public function run(): void",
                "const App\\Alpha\\C = 1",
                "function App\\Alpha\\fnA(): void",
                "function globalHelper(): void",
            ],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/Braced.php",
                    "status": "M",
                    "before": braced,
                    "after": braced.replace("namespace App\\Alpha {", "namespace App\\Beta {"),
                }
            ),
            ["public PHP signature"],
        )

    def test_php_surface_ignores_literal_braces_inside_interpolated_strings_and_heredocs(self) -> None:
        before_php = "\n".join(
            [
                "<?php",
                "namespace App\\UXor\\Sample;",
                "class Formatter {",
                "    private function debug(array $a): string {",
                '        $x = "{$this->name}{";',
                '        $y = "{$a[\'b\']}}";',
                "        $z = <<<EOT",
                "{$this->name}{",
                "EOT;",
                "        return $x . $y . $z;",
                "    }",
                "    public function format(string $value): string {",
                "        return trim($value);",
                "    }",
                "}",
            ]
        )

        private_body_edit = before_php.replace("return $x . $y . $z;", "return $x . $z;")
        self.assertEqual(
            public_surface_reasons(
                {"path": "sample/src/UXor/Sample/Formatter.php", "status": "M", "before": before_php, "after": private_body_edit}
            ),
            [],
        )

        public_sig_edit = before_php.replace(
            "public function format(string $value): string",
            "public function format(string $value, bool $escape = true): string",
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "sample/src/UXor/Sample/Formatter.php", "status": "M", "before": before_php, "after": public_sig_edit}
            ),
            ["public PHP signature"],
        )

    def test_exported_js_class_public_members_trigger_pairing_while_body_and_private_edits_pass(self) -> None:
        base_lib = "\n".join(
            [
                "export class DialogController {",
                "    #closing = null;",
                "    static DEFAULT_DELAY = 150;",
                "    get isDialogOpen() { return true; }",
                "    openDialog(animate = true) {",
                "        this.#sync(animate);",
                "    }",
                "    async closeDialog() {",
                "        return null;",
                "    }",
                "    #sync(flag) { return flag; }",
                "    _helper() { return 1; }",
                "}",
            ]
        )

        internal_edit = (
            base_lib.replace("this.#sync(animate);", "if (animate) this.#sync(true);")
            .replace("#sync(flag) { return flag; }", "#sync(flag) { return !flag; }")
            .replace("_helper() { return 1; }", "_helper(x) { return x; }")
        )
        self.assertEqual(
            public_surface_reasons(
                {"path": "dialog/assets/lib/uxor-dialog.js", "status": "M", "before": base_lib, "after": internal_edit}
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-dialog.js",
                    "status": "M",
                    "before": base_lib,
                    "after": base_lib.replace(
                        "openDialog(animate = true)", "openDialog(animate = true, { restoreFocus = true } = {})"
                    ),
                }
            ),
            ["module exports"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-dialog.js",
                    "status": "M",
                    "before": base_lib,
                    "after": base_lib.replace("async closeDialog()", "async closeDialogNow()"),
                }
            ),
            ["module exports"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-dialog.js",
                    "status": "M",
                    "before": base_lib,
                    "after": base_lib.replace("get isDialogOpen()", "get isOpen()"),
                }
            ),
            ["module exports"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-dialog.js",
                    "status": "M",
                    "before": base_lib,
                    "after": base_lib.replace("static DEFAULT_DELAY = 150;", "static DEFAULT_DELAY = 300;"),
                }
            ),
            ["module exports"],
        )

        default_cls = "export default class {\n    open(fast = false) { return fast; }\n}\n"
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-default.js",
                    "status": "M",
                    "before": default_cls,
                    "after": default_cls.replace("open(fast = false)", "open(fast = true)"),
                }
            ),
            ["module exports"],
        )

    def test_stimulus_controller_surface_catches_public_action_changes_ignoring_body_and_private_edits(self) -> None:
        base_ctrl = "\n".join(
            [
                "import { Controller } from '@hotwired/stimulus';",
                "export default class extends Controller {",
                "    static targets = ['panel'];",
                "    toggle() { this.#render(); }",
                "    #render() { return true; }",
                "    _internal() { return 1; }",
                "}",
            ]
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_ctrl,
                    "after": base_ctrl.replace("this.#render();", "this.#render(); this._internal();").replace(
                        "_internal() { return 1; }", "_internal(v) { return v; }"
                    ),
                }
            ),
            [],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_ctrl,
                    "after": base_ctrl.replace("toggle()", "toggle(event)"),
                }
            ),
            ["controller actions"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": base_ctrl,
                    "after": base_ctrl.replace("toggle() { this.#render(); }", "toggle() { this.#render(); }\n    dismiss() {}"),
                }
            ),
            ["controller actions"],
        )

    def test_twig_surface_catches_data_action_hostile_form_action_rewrites_and_csrf_guard_changes(self) -> None:
        base_form_twig = "\n".join(
            [
                "{%- props",
                "    ## string|null Action URL.",
                "    action = null,",
                "    ## string|null CSRF token.",
                "    token = null,",
                "    ## string Token field name.",
                "    tokenName = '_csrf_token'",
                "-%}",
                "{%- set attributes = attributes|uxor_safe_attributes -%}",
                "{%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}",
                "{%- set _token = token is not null ? token ~ '' : '' -%}",
                "{%- if _action is not null and _token is not empty %}",
                '    <form action="{{ _action }}" method="post" class="flex gap-2" data-turbo="false">',
                '        <input type="hidden" name="{{ tokenName }}" value="{{ _token }}">',
                '        <button type="submit" data-action="click->uxor-confirm#submit">Delete</button>',
                "    </form>",
                "{%- endif %}",
            ]
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": base_form_twig.replace('class="flex gap-2"', 'class="flex gap-4"').replace(
                        ">Delete<", ">Confirm delete<"
                    ),
                }
            ),
            [],
        )

        bypass_via_direct_action = base_form_twig.replace('action="{{ _action }}"', 'action="{{ action }}"')
        self.assertIn(
            "form contract",
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": bypass_via_direct_action,
                }
            ),
        )

        bypass_via_unused_var = base_form_twig.replace(
            "{%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}",
            "{%- set _unused = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}\n{%- set _action = action -%}",
        )
        unused_var_reasons = public_surface_reasons(
            {
                "path": "danger-zone/templates/components/DangerZone.html.twig",
                "status": "M",
                "before": base_form_twig,
                "after": bypass_via_unused_var,
            }
        )
        self.assertIn("uxor_safe_* contract", unused_var_reasons, ", ".join(unused_var_reasons))
        self.assertIn("form contract", unused_var_reasons, ", ".join(unused_var_reasons))

        bypass_via_second_set = base_form_twig.replace(
            "{%- set _token = token is not null ? token ~ '' : '' -%}",
            "{%- set _action = action -%}\n{%- set _token = token is not null ? token ~ '' : '' -%}",
        )
        self.assertIn(
            "form contract",
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": bypass_via_second_set,
                }
            ),
        )

        dropped_csrf_guard = base_form_twig.replace(
            "{%- if _action is not null and _token is not empty %}",
            "{%- if _action is not null %}",
        )
        self.assertIn(
            "CSRF guard",
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": dropped_csrf_guard,
                }
            ),
        )

        dropped_hidden_input = base_form_twig.replace(
            '        <input type="hidden" name="{{ tokenName }}" value="{{ _token }}">\n', ""
        )
        self.assertIn(
            "CSRF guard",
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": dropped_hidden_input,
                }
            ),
        )

        csrf_call_before = '<form action="/logout" method="post"><input type="hidden" name="_csrf_token" value="{{ csrf_token(\'logout\') }}"></form>'
        csrf_call_after = '<form action="/logout" method="post"><input type="hidden" name="_csrf_token" value="{{ csrf_token(\'other\') }}"></form>'
        self.assertIn(
            "CSRF guard",
            public_surface_reasons(
                {
                    "path": "user-menu/templates/components/UserMenu.html.twig",
                    "status": "M",
                    "before": csrf_call_before,
                    "after": csrf_call_after,
                }
            ),
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "danger-zone/templates/components/DangerZone.html.twig",
                    "status": "M",
                    "before": base_form_twig,
                    "after": base_form_twig.replace(
                        'data-action="click->uxor-confirm#submit"', 'data-action="click->uxor-confirm#open"'
                    ),
                }
            ),
            ["data-action"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": "<div {{ attributes.defaults({ 'data-action': 'click->uxor-alert#close' }) }}></div>",
                    "after": "<div {{ attributes.defaults({ 'data-action': 'click->uxor-alert#dismiss' }) }}></div>",
                }
            ),
            ["data-action"],
        )

    def test_public_surface_reasons_fails_closed_on_unclassified_files_and_extractor_failures(self) -> None:
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "oauth/config/uxor_oauth.example.yaml",
                    "status": "M",
                    "before": "security: true\n",
                    "after": "security: false\n",
                }
            ),
            ["unclassified recipe file"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/custom.js",
                    "status": "M",
                    "before": "const a = 1;\n",
                    "after": "const a = 2;\n",
                }
            ),
            ["unclassified recipe file"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/templates/components/Alert.html.twig",
                    "status": "M",
                    "before": "<div>ok</div>",
                    "after": "{% if broken %}<div>no endif</div>",
                }
            ),
            ["unparseable Twig template"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "alert/assets/controllers/uxor_alert_controller.js",
                    "status": "M",
                    "before": "export default class {}",
                    "after": "export default class { open() { ",
                }
            ),
            ["unparseable JS controller"],
        )
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "dialog/assets/lib/uxor-dialog.js",
                    "status": "M",
                    "before": "export function ok() {}",
                    "after": "export function broken( {",
                }
            ),
            ["unparseable JS module"],
        )

        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "sample/src/UXor/Sample/Broken.php",
                    "status": "M",
                    "before": "<?php class Broken {}",
                    "after": "<?php class Broken { public function (",
                }
            ),
            ["PHP surface extraction failed"],
        )

        tmp = tempfile.TemporaryDirectory(prefix="uxor-bad-php-")
        self.addCleanup(tmp.cleanup)
        fake_php = Path(tmp.name) / "fake-php.sh"
        fake_php.write_text('#!/usr/bin/env bash\necho "not-json"\n', encoding="utf-8")
        fake_php.chmod(stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
        prev_php = os.environ.get("PHP_BINARY")
        os.environ["PHP_BINARY"] = str(fake_php)
        try:
            self.assertEqual(
                public_surface_reasons(
                    {
                        "path": "sample/src/UXor/Sample/Ok.php",
                        "status": "M",
                        "before": "<?php class Ok {}",
                        "after": "<?php class Ok {}",
                    }
                ),
                ["PHP surface extraction failed"],
            )
        finally:
            if prev_php is None:
                os.environ.pop("PHP_BINARY", None)
            else:
                os.environ["PHP_BINARY"] = prev_php

    def test_css_tweaks_pass_without_waiver_while_manifest_and_file_ops_require_pairing(self) -> None:
        self.assertEqual(
            public_surface_reasons(
                {
                    "path": "theme/assets/styles/uxor.css",
                    "status": "M",
                    "before": ".a { color: red; }",
                    "after": ".a { color: blue; }",
                }
            ),
            [],
        )
        self.assertEqual(public_surface_reasons({"path": "alert/manifest.json", "status": "M"}), ["manifest.json"])
        self.assertEqual(public_surface_reasons({"path": "alert/assets/styles/new.css", "status": "A"}), ["file added"])
        self.assertEqual(public_surface_reasons({"path": "alert/assets/styles/old.css", "status": "D"}), ["file deleted"])
        self.assertEqual(public_surface_reasons({"path": "alert/templates/Old.html.twig", "status": "R100"}), ["file renamed"])

    # --- the script, in scratch repositories ---

    def test_script_internal_styling_private_js_helper_and_css_tweaks_pass_without_waiver(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "fix(alert): internal padding, private helper, and css tweak",
            {
                "alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-5 rounded-base"'),
                "alert/assets/controllers/uxor_alert_controller.js": BASE_ALERT_JS.replace(
                    "#hide() { this.element.hidden = true; }",
                    "#hide() { this.element.hidden = true; this.#reset(); }\n    #reset() {}",
                ),
                "alert/assets/styles/uxor-alert.css": ".uxor-alert { padding: 1.25rem; }\n",
            },
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 0, res["out"])
        self.assertRegex(res["out"], r"0 recipe\(s\) with public-surface changes")
        self.assertRegex(res["out"], r"1 internal-only skipped")
        self.assertRegex(res["markdown"], r"Internal-only changes skipped.*`alert`")

    def test_script_public_surface_twig_prop_change_without_readme_fails(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "feat(alert): add dismissible prop",
            {
                "alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace(
                    "variant = 'brand'", "variant = 'brand',\n    dismissible = false"
                ),
            },
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 1)
        self.assertRegex(res["out"], r"alert: alert/templates/alert\.html\.twig changed \(props\), alert/README\.md did not\.")
        self.assertRegex(res["out"], r"Docs-waiver: <recipe> <reason>")

    def test_script_stimulus_custom_event_and_file_add_delete_rename_fail_without_readme(self) -> None:
        repo_dir, git, change = self._repository()
        change(
            "feat(alert): emit dismissed event",
            {
                "alert/assets/controllers/uxor_alert_controller.js": BASE_ALERT_JS.replace(
                    "this.dispatch('close')", "this.dispatch('dismissed')"
                ),
            },
        )
        ev = self._run(repo_dir)
        self.assertEqual(ev["status"], 1)
        self.assertRegex(ev["out"], r"changed \(custom events\)")

        change(
            "docs(alert): document event and add modal partial",
            {
                "alert/README.md": "# alert\n\nEvents.\n",
                "modal/templates/extra.html.twig": "<div />\n",
            },
        )
        added = self._run(repo_dir)
        self.assertEqual(added["status"], 1)
        self.assertRegex(
            added["out"], r"modal: modal/templates/extra\.html\.twig changed \(file added\), modal/README\.md did not\."
        )

        change("docs(modal): update", {"modal/README.md": "# modal\n\nExtra.\n"})
        self.assertEqual(self._run(repo_dir)["status"], 0)
        git("mv", "alert/assets/styles/uxor-alert.css", "alert/assets/styles/uxor-alert-v2.css")
        git("commit", "-qm", "refactor(alert): rename stylesheet")
        renamed = self._run(repo_dir, ["--base", "HEAD^"])
        self.assertEqual(renamed["status"], 1)
        self.assertRegex(renamed["out"], r"alert: .*changed \(file added, file deleted\), alert/README\.md did not\.")

    def test_script_php_internal_body_fix_passes_while_public_signature_change_fails(self) -> None:
        repo_dir, _git, change = self._repository()
        base_php = "<?php\nclass Helper {\n    public function run(int $n): int {\n        return $n + 1;\n    }\n}\n"
        change(
            "feat(alert): add php helper and doc",
            {
                "alert/src/UXor/Alert/Helper.php": base_php,
                "alert/README.md": "# alert\n\nHelper.\n",
            },
        )
        change(
            "fix(alert): internal php math fix",
            {"alert/src/UXor/Alert/Helper.php": base_php.replace("return $n + 1;", "return $n + 2;")},
        )
        internal_res = self._run(repo_dir, ["--base", "HEAD^"])
        self.assertEqual(internal_res["status"], 0, internal_res["out"])
        self.assertRegex(internal_res["out"], r"1 internal-only skipped")

        change(
            "feat(alert): add optional step arg",
            {
                "alert/src/UXor/Alert/Helper.php": base_php.replace(
                    "public function run(int $n): int", "public function run(int $n, int $step = 1): int"
                ),
            },
        )
        public_res = self._run(repo_dir, ["--base", "HEAD^"])
        self.assertEqual(public_res["status"], 1)
        self.assertRegex(public_res["out"], r"changed \(public PHP signature\)")

    def test_script_unnecessary_waiver_on_internal_change_passes_and_reports_not_needed(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "fix(alert): padding tweak\n\nDocs-waiver: alert styling only",
            {"alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-6"')},
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 0, res["out"])
        self.assertRegex(res["out"], r"Not needed: the waiver for alert")

    def test_script_manifest_change_counts_as_public_surface_readme_and_tests_alone_need_nothing(self) -> None:
        repo_dir, _git, change = self._repository()
        change("docs(alert): x", {"alert/README.md": "# alert\n\nMore.\n", "alert/tests/a.spec.ts": "x\n"})
        self.assertEqual(self._run(repo_dir)["status"], 0)
        change("chore(modal): x", {"modal/manifest.json": '{"a":1}\n'})
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 1)
        self.assertRegex(res["out"], r"modal: modal/manifest\.json changed \(manifest\.json\)")

    def test_script_public_surface_change_with_waiver_passes_and_lists_it_in_log_and_summary(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "fix(alert): x\n\nDocs-waiver: alert internal target rename, README omits target names",
            {
                "alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace(
                    'data-uxor-alert-target="alert"', 'data-uxor-alert-target="box"'
                ),
            },
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 0, res["out"])
        self.assertRegex(res["out"], r"1 waiver\(s\) accepted")
        self.assertRegex(res["out"], r"Waived: alert \([0-9a-f]{7}\): internal target rename, README omits target names")
        self.assertRegex(
            res["markdown"], r"\| `alert` \| [0-9a-f]{7} \| internal target rename, README omits target names \|"
        )

    def test_script_waiver_in_a_later_commit_of_the_range_counts(self) -> None:
        repo_dir, git, change = self._repository()
        change(
            "fix(alert): change default variant",
            {"alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'")},
        )
        git("commit", "-q", "--allow-empty", "-m", "chore: waive\n\nDocs-waiver: alert documented in next release")
        self.assertEqual(self._run(repo_dir)["status"], 0)

    def test_script_waiver_for_another_recipe_fails_and_is_reported_unused(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "fix(alert): x\n\nDocs-waiver: modal not this one",
            {"alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace("{% block content %}", "{% block body %}")},
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 1)
        self.assertRegex(res["out"], r"alert: alert/templates/alert\.html\.twig changed \(blocks\), alert/README\.md did not\.")
        self.assertRegex(res["out"], r"Not needed: the waiver for modal")

    def test_script_waiver_with_empty_reason_fails_even_on_internal_only_change(self) -> None:
        repo_dir, _git, change = self._repository()
        change(
            "fix(alert): x\n\nDocs-waiver: alert",
            {"alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-6"')},
        )
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 1)
        self.assertRegex(res["out"], r"Docs-waiver in [0-9a-f]{7}: alert has no reason")

    def test_script_merge_bringing_dev_in_adds_nothing_even_if_dev_changed_a_recipe(self) -> None:
        repo_dir, git, change = self._repository()
        git("checkout", "-q", "dev")
        change(
            "feat(modal): on dev",
            {"modal/templates/modal.html.twig": BASE_MODAL_TWIG.replace("open = false", "open = true")},
        )
        git("update-ref", "refs/remotes/origin/dev", "dev")
        git("checkout", "-q", "feature")
        git("merge", "-q", "--no-ff", "-m", "Merge dev", "dev")
        res = self._run(repo_dir)
        self.assertEqual(res["status"], 0, res["out"])
        self.assertRegex(res["out"], r"\(1 commit\(s\)\): 0 recipe\(s\) with public-surface changes")
        change(
            "feat(alert): x",
            {
                "alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'"),
                "alert/README.md": "# alert\n\nNew.\n",
            },
        )
        self.assertRegex(self._run(repo_dir)["out"], r"1 recipe\(s\) with public-surface changes, 1 with their README")

    def test_script_on_dev_or_with_empty_base_nothing_is_compared_and_base_picks_range(self) -> None:
        repo_dir, git, change = self._repository()
        change(
            "feat(alert): x",
            {"alert/templates/alert.html.twig": BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'")},
        )
        self.assertRegex(self._run(repo_dir, ["--base", ""])["out"], r"no base")
        self.assertEqual(self._run(repo_dir, ["--base", "HEAD"])["status"], 0)
        self.assertEqual(self._run(repo_dir, ["--base", "HEAD^"])["status"], 1)
        git("checkout", "-q", "dev")
        git("merge", "-q", "feature")
        self.assertRegex(self._run(repo_dir)["out"], r"no base")


if __name__ == "__main__":
    unittest.main()
