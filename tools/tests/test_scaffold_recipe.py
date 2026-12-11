"""Unit and real-validator integration tests for tools/scaffold-recipe.py and tools/lib/scaffold.py.

Run: python3 -I -S -B -m unittest tools/tests/test_scaffold_recipe.py
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.check_kit_archive import check_repository_archive
from tools.fence_coverage import _ANY_FENCE_RE, _EXAMPLE_FENCE_RE, base_id
from tools.lib.js_ast import extract_controller_surface, scan_js_sinks
from tools.lib.kit import REPO_ROOT, load_strict_json, loads_strict_json, read_utf8
from tools.lib.scaffold import (
    DEFAULT_RECIPE_SCHEMA,
    build_spec,
    format_next_steps,
    plan_recipe_files,
    read_recipe_categories,
    slug_to_pascal,
    slug_to_snake,
    slug_to_title,
    write_recipe_files,
)
from tools.readme_pairing import extract_twig_surface
from tools.readme_versions import check_readme
from tools.recipe_contracts import (
    check_recipe_contracts,
    extract_twig_component_tags,
    load_kit_contracts,
    load_locked_composer_versions,
)
from tools.recipe_imports import check_recipe_imports, load_kit as load_import_kit


class ScaffoldRecipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.locked_composer = load_locked_composer_versions(REPO_ROOT)
        cls.base_contracts = load_kit_contracts(REPO_ROOT)
        cls.base_imports = load_import_kit(REPO_ROOT)

    def _make_temp_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-scaffold-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "docs").mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / "manifest.json", root / "manifest.json")
        shutil.copy2(REPO_ROOT / "docs" / "RECIPES.md", root / "docs" / "RECIPES.md")
        (root / "stat-card").mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / "stat-card" / "manifest.json", root / "stat-card" / "manifest.json")
        return root

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools" / "scaffold-recipe.py"), *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def test_name_derivations(self) -> None:
        self.assertEqual(slug_to_pascal("status-pill"), "StatusPill")
        self.assertEqual(slug_to_title("status-pill"), "Status Pill")
        self.assertEqual(slug_to_snake("status-pill"), "status_pill")

    def test_input_validation_rejects_invalid_slugs_types_names_and_categories(self) -> None:
        for bad_slug in ("", "StatusPill", "status_pill", "1bad", "-bad", "bad-", "bad--slug", "../escape", "a/b"):
            with self.subTest(bad_slug=bad_slug):
                with self.assertRaises(ValueError):
                    build_spec(bad_slug, root=REPO_ROOT)

        for reserved in ("test-host", "tools", "website", "docs", "tests", "vendor"):
            with self.subTest(reserved=reserved):
                with self.assertRaises(ValueError):
                    build_spec(reserved, root=REPO_ROOT)

        with self.assertRaises(ValueError):
            build_spec("status-pill", recipe_type="widget", root=REPO_ROOT)

        with self.assertRaises(ValueError):
            build_spec("status-pill", name="status_pill", root=REPO_ROOT)

        with self.assertRaises(ValueError):
            build_spec("status-pill", category="Nonexistent Category", root=REPO_ROOT)

        with self.assertRaises(ValueError):
            build_spec("status-pill", title="Line 1\nLine 2", root=REPO_ROOT)

        with self.assertRaises(ValueError):
            build_spec("status-pill", summary="Line 1\nLine 2", root=REPO_ROOT)

        normalized = build_spec("status-pill", category="basic components", root=REPO_ROOT)
        self.assertEqual(normalized.category, "Basic components")
        self.assertIn("Basic components", read_recipe_categories(REPO_ROOT))

    def test_display_text_validation_rejects_control_bidi_and_delimiter_mutations(self) -> None:
        rejected_cases = (
            ("nul-control", "Status\x00Pill"),
            ("bel-control", "Status\x07Pill"),
            ("tab-control", "Status\tPill"),
            ("leading-tab", "\tStatus Pill"),
            ("lf-control", "Line 1\nLine 2"),
            ("trailing-lf", "Status Pill\n"),
            ("cr-control", "Line 1\rLine 2"),
            ("esc-control", "Status\x1b[31mPill"),
            ("del-control", "Status\x7fPill"),
            ("nel-control", "Status\u0085Pill"),
            ("line-sep", "Status\u2028Pill"),
            ("para-sep", "Status\u2029Pill"),
            ("bidi-lre", "Status\u202aPill"),
            ("bidi-rle", "Status\u202bPill"),
            ("bidi-pdf", "Status\u202cPill"),
            ("bidi-lro", "Status\u202dPill"),
            ("bidi-rlo", "Status\u202ePill"),
            ("bidi-lri", "Status\u2066Pill"),
            ("bidi-rli", "Status\u2067Pill"),
            ("bidi-fsi", "Status\u2068Pill"),
            ("bidi-pdi", "Status\u2069Pill"),
            ("bidi-lrm", "Status\u200ePill"),
            ("bidi-rlm", "Status\u200fPill"),
            ("bidi-alm", "Status\u061cPill"),
            ("twig-comment-close", "Pill #} {{ dump() }}"),
            ("twig-comment-open", "Pill {# comment"),
            ("twig-expr-open", "Pill {{ app.request }}"),
            ("twig-expr-close", "Pill }} tail"),
            ("twig-tag-open", "Pill {% set x = 1 %}"),
            ("twig-tag-close", "Pill %} tail"),
            ("html-script", "<script>alert(1)</script>"),
            ("html-lt", "Status < Pill"),
            ("html-gt", "Status > Pill"),
            ("md-backtick-fence", "Pill ```twig"),
            ("md-tilde-fence", "Pill ~~~"),
        )

        for label, bad_value in rejected_cases:
            with self.subTest(field="title", case=label):
                with self.assertRaises(ValueError):
                    build_spec("status-pill", title=bad_value, root=REPO_ROOT)
            with self.subTest(field="summary", case=label):
                with self.assertRaises(ValueError):
                    build_spec("status-pill", summary=bad_value, root=REPO_ROOT)

    def test_quotes_and_backslashes_are_context_safely_encoded_across_all_outputs(self) -> None:
        safe_mutations = (
            ("single-quote", "Bob's Status Pill", "Bob's compact pill."),
            ("double-quote", 'Pro "Elite" Pill', 'A "highlighted" pill.'),
            ("backslash", r"Path\Style\Pill", r"Uses C:\path\tokens."),
            ("unicode", "Café Résumé Pill", "Displays café résumé badges cleanly."),
            (
                "combined-quotes-backslash-js-breakout",
                r"""Bob's "Pro" \'); alert(1); //""",
                r"""Summary with 'single', "double", \, and | pipe.""",
            ),
        )
        get_by_text_re = re.compile(
            r"""page\.getByText\(("(?:\\.|[^"\\])*"), \{ exact: true \}\)"""
        )

        root = self._make_temp_root()
        lint_targets: list[str] = []
        for idx, (label, title_val, summary_val) in enumerate(safe_mutations):
            for recipe_type in ("component", "block", "layout"):
                slug = f"mut-{recipe_type}-{idx}"
                with self.subTest(case=label, recipe_type=recipe_type):
                    spec = build_spec(
                        slug,
                        recipe_type=recipe_type,
                        title=title_val,
                        summary=summary_val,
                        stimulus=True,
                        root=root,
                    )
                    planned = plan_recipe_files(spec, root=root)
                    write_recipe_files(spec, planned, root=root)
                    lint_targets.extend(
                        str(root / rel)
                        for rel in planned
                        if rel.endswith(".md") or rel.endswith(".twig")
                    )

                    candidate_contracts = load_kit_contracts(root)
                    self.assertEqual(
                        check_recipe_contracts(
                            {**self.base_contracts, slug: candidate_contracts[slug]},
                            locked_composer=self.locked_composer,
                        ),
                        [],
                    )
                    candidate_imports = load_import_kit(root)
                    self.assertEqual(
                        check_recipe_imports({**self.base_imports, slug: candidate_imports[slug]}),
                        [],
                    )

                    for rel, content in planned.items():
                        if rel.endswith(".twig"):
                            surface = extract_twig_surface(content)
                            self.assertIn("content", surface["blocks"])

                    readme = planned[f"{slug}/README.md"]
                    self.assertEqual(check_readme(slug, readme), [])
                    if recipe_type == "block":
                        tags = extract_twig_component_tags(readme)
                        self.assertGreaterEqual(len(tags), 2)
                        if '"' in title_val or "\\" in title_val:
                            self.assertIn("{% set heading = '", readme)
                            self.assertIn(':heading="heading"', readme)
                            self.assertNotIn(f'heading="{title_val}"', readme)

                    test_stub = planned[f"{slug}/tests/{slug}.spec.ts"]
                    self.assertEqual(scan_js_sinks(test_stub), [])
                    if recipe_type != "layout":
                        match = get_by_text_re.search(test_stub)
                        self.assertIsNotNone(match, f"expected exact JSON-encoded getByText in:\n{test_stub}")
                        assert match is not None
                        self.assertEqual(json.loads(match.group(1)), title_val)
                        self.assertNotIn(f"getByText('{title_val}')", test_stub)

                    steps = format_next_steps(spec, sorted(planned.keys()))
                    if "|" in summary_val:
                        self.assertIn(summary_val.replace("|", "\\|"), steps)

        docs_lint = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools" / "docs_lint.py"), *lint_targets],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(docs_lint.returncode, 0, f"docs_lint failed on mutated recipes:\n{docs_lint.stderr}")

        icon_lint = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools" / "icon_lint.py"), *lint_targets],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(icon_lint.returncode, 0, f"icon_lint failed on mutated recipes:\n{icon_lint.stderr}")

    def test_dry_run_existing_refusal_force_and_symlink_protection(self) -> None:
        root = self._make_temp_root()
        spec = build_spec("status-pill", stimulus=True, php=True, root=root)
        planned = plan_recipe_files(spec, root=root)

        dry_paths = write_recipe_files(spec, planned, root=root, dry_run=True)
        self.assertEqual(dry_paths, sorted(planned.keys()))
        self.assertFalse((root / "status-pill").exists(), "dry-run must not create any files")

        written = write_recipe_files(spec, planned, root=root, dry_run=False)
        self.assertEqual(written, sorted(planned.keys()))
        self.assertTrue((root / "status-pill" / "manifest.json").is_file())

        with self.assertRaises(FileExistsError):
            write_recipe_files(spec, planned, root=root, dry_run=False, force=False)
        with self.assertRaises(FileExistsError):
            write_recipe_files(spec, planned, root=root, dry_run=True, force=False)

        overwritten = write_recipe_files(spec, planned, root=root, dry_run=False, force=True)
        self.assertEqual(overwritten, sorted(planned.keys()))

        outside = tempfile.TemporaryDirectory(prefix="uxor-scaffold-outside-")
        self.addCleanup(outside.cleanup)
        sym_spec = build_spec("linked-pill", root=root)
        sym_files = plan_recipe_files(sym_spec, root=root)
        os.symlink(outside.name, root / "linked-pill")
        with self.assertRaises(ValueError):
            write_recipe_files(sym_spec, sym_files, root=root, force=True)

    def test_generated_recipes_pass_real_uxor_validators_across_all_types_and_flags(self) -> None:
        cases = (
            ("status-pill", "component", False, False),
            ("status-pill-js", "component", True, False),
            ("status-pill-php", "component", False, True),
            ("status-pill-full", "component", True, True),
            ("promo-banner", "block", True, True),
            ("marketing-shell", "layout", True, True),
        )

        root = self._make_temp_root()
        for slug, recipe_type, stimulus, php in cases:
            with self.subTest(slug=slug, recipe_type=recipe_type, stimulus=stimulus, php=php):
                spec = build_spec(
                    slug,
                    recipe_type=recipe_type,
                    stimulus=stimulus,
                    php=php,
                    root=root,
                )
                planned = plan_recipe_files(spec, root=root)
                write_recipe_files(spec, planned, root=root)

                manifest = load_strict_json(root / slug / "manifest.json")
                self.assertEqual(manifest["$schema"], DEFAULT_RECIPE_SCHEMA)
                self.assertEqual(manifest["type"], "block" if recipe_type == "block" else "component")
                self.assertEqual(manifest["name"], spec.name)

                # 1. Real tools/recipe_contracts.py validator (full kit + locked Composer versions).
                candidate_contracts = load_kit_contracts(root)
                combined_contracts = {
                    **self.base_contracts,
                    slug: candidate_contracts[slug],
                }
                contract_problems = check_recipe_contracts(
                    combined_contracts,
                    locked_composer=self.locked_composer,
                )
                self.assertEqual(contract_problems, [], f"recipe_contracts failed for {slug}: {contract_problems}")

                # 2. Real tools/recipe_imports.py validator (full kit).
                candidate_imports = load_import_kit(root)
                combined_imports = {
                    **self.base_imports,
                    slug: candidate_imports[slug],
                }
                import_problems = check_recipe_imports(combined_imports)
                self.assertEqual(import_problems, [], f"recipe_imports failed for {slug}: {import_problems}")

                # 3. Real tools/readme_versions.py & fence_coverage example-fence rules.
                readme_text = read_utf8(root / slug / "README.md")
                readme_problems = check_readme(slug, readme_text)
                self.assertEqual(readme_problems, [], f"readme_versions failed for {slug}: {readme_problems}")
                self.assertIn("<!-- recipe-source-note -->", readme_text)

                example_matches = list(_EXAMPLE_FENCE_RE.finditer(readme_text))
                read_lines = {readme_text[: m.start()].count("\n") + 1 for m in example_matches}
                for m in example_matches:
                    opts = loads_strict_json(m.group(2))
                    self.assertIs(opts.get("preview"), True)
                    self.assertNotIn("error", base_id(readme_text[: m.start()]))
                for m in _ANY_FENCE_RE.finditer(readme_text):
                    info = m.group(3).strip()
                    line_num = readme_text[: m.start()].count("\n") + 1
                    if "{" in info or "preview" in info.lower():
                        self.assertIn(line_num, read_lines, f"{slug}/README.md:{line_num} malformed preview fence")
                if recipe_type != "layout":
                    self.assertGreaterEqual(len(example_matches), 1, f"{slug}/README.md needs an opening preview example")

                # 4. Real tools/docs_lint.py & tools/icon_lint.py on generated README and templates.
                lint_targets = [
                    str(root / rel)
                    for rel in planned
                    if rel.endswith(".md") or rel.endswith(".twig")
                ]
                docs_lint = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools" / "docs_lint.py"), *lint_targets],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                self.assertEqual(docs_lint.returncode, 0, f"docs_lint failed for {slug}:\n{docs_lint.stderr}")

                icon_lint = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools" / "icon_lint.py"), *lint_targets],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                self.assertEqual(icon_lint.returncode, 0, f"icon_lint failed for {slug}:\n{icon_lint.stderr}")

                # 5. Real Twig surface extractor (from tools/readme_pairing.py).
                for rel, content in planned.items():
                    if rel.endswith(".twig"):
                        surface = extract_twig_surface(content)
                        self.assertIn("content", surface["blocks"])
                        if recipe_type != "layout":
                            self.assertTrue(
                                any("uxor_safe_attributes" in item for item in surface["safe_filters"]),
                                f"{rel} must apply uxor_safe_attributes",
                            )
                        if stimulus:
                            self.assertTrue(
                                any(spec.controller_id in item for item in surface["controllers"]),
                                f"{rel} must attach {spec.controller_id}",
                            )

                # 6. Real JS AST sink & Stimulus controller surface check.
                if stimulus:
                    ctrl_rel = f"{slug}/assets/controllers/{spec.controller_filename}"
                    ctrl_source = planned[ctrl_rel]
                    self.assertEqual(scan_js_sinks(ctrl_source), [])
                    ctrl_surface = extract_controller_surface(ctrl_source)
                    self.assertTrue(any("root" in item for item in ctrl_surface["targets"]), ctrl_surface)
                    self.assertTrue(any("active" in item for item in ctrl_surface["values"]), ctrl_surface)
                    self.assertTrue(any("toggle" in item for item in ctrl_surface["events"]), ctrl_surface)

                # 7. Real PHP syntax, surface, and sink checks when PHP CLI is available.
                if php and shutil.which("php"):
                    php_path = root / slug / "src" / "UXor" / spec.name / f"{spec.name}.php"
                    lint_php = subprocess.run(
                        ["php", "-l", "-f", str(php_path)],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(lint_php.returncode, 0, lint_php.stderr)

                    surface_proc = subprocess.run(
                        ["php", str(REPO_ROOT / "tools" / "php-surface.php"), str(php_path)],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(surface_proc.returncode, 0, surface_proc.stderr)
                    php_surface = loads_strict_json(surface_proc.stdout)
                    self.assertTrue(
                        any(f"App\\UXor\\{spec.name}\\{spec.name}" in decl for decl in php_surface["declarations"]),
                        php_surface,
                    )
                    if recipe_type != "layout":
                        self.assertTrue(
                            any("AsTwigComponent" in attr for attr in php_surface["attributes"]),
                            php_surface,
                        )

                    sinks_proc = subprocess.run(
                        ["php", str(REPO_ROOT / "tools" / "lib" / "php-sinks.php")],
                        input=json.dumps([{"path": str(php_path), "source": read_utf8(php_path)}]),
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(sinks_proc.returncode, 0, sinks_proc.stderr)
                    self.assertEqual(loads_strict_json(sinks_proc.stdout), [])

                # 8. Generated Playwright spec uses exact text matching so component default & subtle labels never collide.
                spec_rel = f"{slug}/tests/{slug}.spec.ts"
                spec_source = planned[spec_rel]
                if recipe_type != "layout":
                    expected_call = f"page.getByText({json.dumps(spec.title)}, {{ exact: true }})"
                    self.assertIn(expected_call, spec_source)
                    if recipe_type == "component":
                        default_text = spec.title
                        subtle_text = f"Subtle {spec.title.lower()}"
                        self.assertIn(f">{default_text}</twig:{spec.name}>", readme_text)
                        self.assertIn(f">{subtle_text}</twig:{spec.name}>", readme_text)
                        # Substring case-insensitive matching would collide; exact matching distinguishes them.
                        self.assertIn(default_text.lower(), subtle_text.lower())
                        self.assertNotEqual(default_text, subtle_text)

    def test_scaffolded_recipe_passes_real_kit_archive_allowlist(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-scaffold-archive-")
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)

        def _git(*args: str) -> None:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "-c",
                    "user.name=Local Test",
                    "-c",
                    "user.email=test@example.invalid",
                    *args,
                ],
                check=True,
                capture_output=True,
                text=True,
            )

        _git("init", "-q")
        (repo / ".gitattributes").write_text(
            "/.gitattributes export-ignore\n/*/tests export-ignore\n",
            encoding="utf-8",
        )
        for root_file in ("INSTALL.md", "LICENSE", "NOTICE", "README.md", "icon.svg", "kit.css", "kit.js", "manifest.json"):
            shutil.copy2(REPO_ROOT / root_file, repo / root_file)

        spec = build_spec("status-pill", stimulus=True, php=True, root=REPO_ROOT)
        write_recipe_files(spec, plan_recipe_files(spec, root=REPO_ROOT), root=repo)

        _git("add", "-A")
        _git("commit", "-q", "-m", "add scaffolded recipe")

        archive_result = check_repository_archive(repo, "HEAD")
        self.assertEqual(archive_result["problems"], [], archive_result["problems"])
        self.assertEqual(archive_result["recipeCount"], 1)

    def test_cli_isolated_invocation_and_next_steps_output(self) -> None:
        root = self._make_temp_root()

        dry = self._run_cli(
            "status-pill",
            "--type=block",
            "--stimulus",
            "--php",
            "--category",
            "Blocks",
            "--dry-run",
            "--root",
            str(root),
        )
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("Would create 6 file(s) for recipe 'status-pill' (block):", dry.stdout)
        self.assertIn("docs/RECIPES.md under `## Blocks`", dry.stdout)
        self.assertIn("status-pill/README.md) ✦", dry.stdout)
        self.assertIn("test-host/composer.json", dry.stdout)
        self.assertIn('"App\\\\UXor\\\\StatusPill\\\\": "../status-pill/src/UXor/StatusPill/"', dry.stdout)
        self.assertIn("test-host/config/services.yaml", dry.stdout)
        self.assertIn("App\\UXor\\StatusPill\\:", dry.stdout)
        self.assertIn("resource: '../../status-pill/src/UXor/StatusPill/'", dry.stdout)
        self.assertIn("./tools/check --changed", dry.stdout)
        self.assertFalse((root / "status-pill").exists())

        real = self._run_cli(
            "status-pill",
            "--type=component",
            "--stimulus",
            "--no-test",
            "--root",
            str(root),
        )
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertIn("Created 4 file(s) for recipe 'status-pill' (component):", real.stdout)
        self.assertNotIn("test-host/config/services.yaml", real.stdout)
        self.assertNotIn("test-host/composer.json", real.stdout)
        self.assertTrue((root / "status-pill" / "assets" / "controllers" / "uxor_status_pill_controller.js").is_file())
        self.assertFalse((root / "status-pill" / "tests").exists())

        duplicate = self._run_cli("status-pill", "--root", str(root))
        self.assertEqual(duplicate.returncode, 1)
        self.assertIn("already exists", duplicate.stderr)

        forced = self._run_cli("status-pill", "--force", "--root", str(root))
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertTrue((root / "status-pill" / "tests" / "status-pill.spec.ts").is_file())

        # Verify format_next_steps explicitly notes Toolkit schema mapping for layouts.
        layout_spec = build_spec("marketing-shell", recipe_type="layout", root=root)
        steps = format_next_steps(layout_spec, sorted(plan_recipe_files(layout_spec, root=root).keys()))
        self.assertIn('"type": "component"', steps)


if __name__ == "__main__":
    unittest.main()
