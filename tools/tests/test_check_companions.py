"""Unit tests for tools/check_companions.py landing-page scanning, allow-plugins parity, and --no-dev accuracy.

Run: python3 -B -m unittest tools/tests/test_check_companions.py
"""

from collections.abc import Callable
import json
import unittest

from tools.check_companions import (
    COMPANION_CHECKED_CONFIGS,
    COMPANION_CHECKED_TEMPLATES,
    COMPANION_POLICY,
    companion_docs_policy_problems,
    load_companion_checked_files,
    strip_visible_comments,
)
from tools.lib.config import WEBSITE_SITE_CONFIG_REL
from tools.lib.kit import REPO_ROOT


class CheckCompanionsTemplateAndQuickStartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.checked_files = load_companion_checked_files(REPO_ROOT)

    def _mutate(self, path: str, transform: Callable[[str], str]) -> str:
        mutated = dict(self.checked_files)
        mutated[path] = transform(mutated[path])
        return "\n".join(companion_docs_policy_problems(mutated))

    def test_loads_and_passes_website_landing_page_and_site_config_alongside_markdown(self) -> None:
        for template in COMPANION_CHECKED_TEMPLATES:
            self.assertIn(template, self.checked_files)
        for cfg_rel in COMPANION_CHECKED_CONFIGS:
            self.assertIn(cfg_rel, self.checked_files)
        self.assertIn("INSTALL.md", self.checked_files)
        self.assertIn("README.md", self.checked_files)
        self.assertIn("FOR-AGENTS.md", self.checked_files)
        self.assertEqual(companion_docs_policy_problems(self.checked_files), [])

    def test_install_checks_compatibility_for_each_package(self) -> None:
        for entry in COMPANION_POLICY:
            with self.subTest(package=entry["packageName"]):
                original = entry["testedCompatibility"]
                other = next(row["testedCompatibility"] for row in COMPANION_POLICY if row["testedCompatibility"] != original)
                problems = self._mutate("INSTALL.md", lambda text: text.replace(f"Tested on {original}.", f"Tested on {other}."))
                self.assertIn(f"INSTALL.md row for {entry['packageName']} missing tested compatibility", problems)

    def test_quick_starts_offer_the_symple_opt_out_before_installing(self) -> None:
        opt_out = "composer config --json extra.symple.auto-setup false"
        for path in ("README.md", "INSTALL.md", "FOR-AGENTS.md"):
            with self.subTest(path=path):
                text = strip_visible_comments(self.checked_files[path], is_template=False)
                before, install, _ = text.partition("composer require ")
                self.assertTrue(install)
                self.assertIn(opt_out, before)

    def test_site_config_and_landing_page_reject_stale_plugins_missing_plugin_undeclared_pkg_and_handoff(self) -> None:
        site_cfg = WEBSITE_SITE_CONFIG_REL
        landing = "website/templates/pages/index.html.twig"

        stale_plugin = self._mutate(
            site_cfg,
            lambda s: s.replace(
                '"composer config allow-plugins.minspec/symple true"',
                '"composer config allow-plugins.minspec/symple true", "composer config allow-plugins.carthage-software/mago true"',
            ),
        )
        self.assertRegex(stale_plugin, r"config/website/site\.json configures undeclared or stale Composer plugin allow-plugins\.carthage-software/mago")

        missing_plugin = self._mutate(
            site_cfg,
            lambda s: s.replace('      "composer config allow-plugins.minspec/symple true",\n', ""),
        )
        self.assertRegex(missing_plugin, r"config/website/site\.json runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple")

        undeclared_pkg = self._mutate(
            site_cfg,
            lambda s: s.replace("composer require --dev minspec/uxor-companion", "composer require --dev minspec/nonexistent"),
        )
        self.assertRegex(undeclared_pkg, r"config/website/site\.json runs composer require for undeclared companion package minspec/nonexistent")

        missing_handoff = self._mutate(
            landing,
            lambda s: s.replace("#optional-companion-packages", "#unrelated"),
        )
        self.assertRegex(missing_handoff, r"website/templates/pages/index\.html\.twig advertises executable companion tooling without linking its trust/security handoff")

    def test_rejects_inaccurate_disappears_with_no_dev_wording_across_docs_and_landing_page(self) -> None:
        for path, snippet in (
            ("INSTALL.md", "It disappears completely with `--no-dev`.\n"),
            ("README.md", "It disappears with `--no-dev`.\n"),
            ("FOR-AGENTS.md", "Disappears completely with `--no-dev`.\n"),
            ("website/templates/pages/index.html.twig", "<p>Disappears completely with <code>--no-dev</code>.</p>\n"),
        ):
            with self.subTest(path=path):
                output = self._mutate(path, lambda s, add=snippet: s + "\n" + add)
                self.assertRegex(output, rf"{path.replace('.', r'\.')} must not claim companions disappear with --no-dev")

    def test_markdown_quick_start_rejects_stale_allow_plugins_and_undeclared_companion_require(self) -> None:
        for path in ("INSTALL.md", "README.md", "FOR-AGENTS.md"):
            with self.subTest(path=path):
                stale = self._mutate(
                    path,
                    lambda s: s.replace(
                        "composer config allow-plugins.minspec/symple true",
                        "composer config allow-plugins.minspec/symple true\ncomposer config allow-plugins.vendor/obsolete true",
                    ),
                )
                self.assertRegex(stale, r"configures undeclared or stale Composer plugin allow-plugins\.vendor/obsolete")

                undeclared = self._mutate(
                    path,
                    lambda s: s.replace("composer require --dev minspec/uxor-companion", "composer require --dev minspec/stale-pkg"),
                )
                self.assertRegex(undeclared, r"runs composer require for undeclared companion package minspec/stale-pkg")

    def test_rejects_comment_hidden_approvals_and_handoff_links_in_template_and_markdown(self) -> None:
        landing = "website/templates/pages/index.html.twig"
        inline_placeholder = '<pre tabindex="0"><code>{{ quickstart_agent_commands|join("\\n") }}</code></pre>'
        inline_base = (
            '<pre tabindex="0"><code>composer config allow-plugins.symfony/ai-mate-composer-plugin true\n'
            "composer config allow-plugins.minspec/symple true\n"
            "composer require --dev minspec/uxor-companion</code></pre>"
        )

        twig_commented_approval = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                inline_base.replace(
                    "composer config allow-plugins.minspec/symple true",
                    "{# composer config allow-plugins.minspec/symple true #}",
                ),
            ),
        )
        self.assertRegex(
            twig_commented_approval,
            r"runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        html_commented_approval = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                inline_base.replace(
                    "composer config allow-plugins.minspec/symple true",
                    "<!-- composer config allow-plugins.minspec/symple true -->",
                ),
            ),
        )
        self.assertRegex(
            html_commented_approval,
            r"runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        shell_commented_approval = self._mutate(
            WEBSITE_SITE_CONFIG_REL,
            lambda s: s.replace(
                "composer config allow-plugins.minspec/symple true",
                "# composer config allow-plugins.minspec/symple true",
            ),
        )
        self.assertRegex(
            shell_commented_approval,
            r"runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        # Hide every handoff link in index.html.twig inside Twig or HTML comments.
        twig_commented_handoff = self._mutate(
            landing,
            lambda s: s.replace(
                '<a href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a>',
                '{# <a href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a> #}',
            ),
        )
        self.assertRegex(
            twig_commented_handoff,
            r"website/templates/pages/index\.html\.twig advertises executable companion tooling without linking its trust/security handoff",
        )

        html_commented_handoff = self._mutate(
            landing,
            lambda s: s.replace(
                '<a href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a>',
                '<!-- <a href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a> -->',
            ),
        )
        self.assertRegex(
            html_commented_handoff,
            r"website/templates/pages/index\.html\.twig advertises executable companion tooling without linking its trust/security handoff",
        )

        # Markdown: HTML-commented fenced approval block and HTML-commented handoff link must both fail.
        commands = json.loads(self.checked_files[WEBSITE_SITE_CONFIG_REL])["quickStart"]["agentCommands"]
        md_commented_fence = self._mutate(
            "README.md",
            lambda s: s.replace(
                "```bash\n" + "\n".join(commands) + "\n```",
                "<!--\n```bash\n"
                "composer config allow-plugins.symfony/ai-mate-composer-plugin true\n"
                "composer config allow-plugins.minspec/symple true\n"
                "```\n-->\n\n```bash\ncomposer require --dev minspec/uxor-companion\n```",
            ),
        )
        self.assertRegex(
            md_commented_fence,
            r"README\.md runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        md_commented_handoff = self._mutate(
            "README.md",
            lambda s: s.replace(
                "[Optional companion packages](INSTALL.md#optional-companion-packages)",
                "<!-- [Optional companion packages](INSTALL.md#optional-companion-packages) -->",
            ),
        )
        self.assertRegex(
            md_commented_handoff,
            r"README\.md advertises executable companion tooling without linking its trust/security handoff",
        )

    def test_rejects_reversed_allow_plugins_order_and_accepts_preceding_setup_block_in_same_section(self) -> None:
        site_cfg = WEBSITE_SITE_CONFIG_REL
        landing = "website/templates/pages/index.html.twig"
        inline_placeholder = '<pre tabindex="0"><code>{{ quickstart_agent_commands|join("\\n") }}</code></pre>'

        def approve_after_install(source: str) -> str:
            config = json.loads(source)
            commands = config["quickStart"]["agentCommands"]
            approval = "composer config allow-plugins.minspec/symple true"
            commands.remove(approval)
            commands.append(approval)
            return json.dumps(config)

        reversed_site_cfg = self._mutate(site_cfg, approve_after_install)
        self.assertRegex(
            reversed_site_cfg,
            r"config/website/site\.json runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        chained_reversed_landing = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                '<pre tabindex="0"><code>composer config allow-plugins.symfony/ai-mate-composer-plugin true\n'
                "composer require --dev minspec/uxor-companion && composer config allow-plugins.minspec/symple true</code></pre>",
            ),
        )
        self.assertRegex(
            chained_reversed_landing,
            r"website/templates/pages/index\.html\.twig runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        reversed_md = self._mutate(
            "INSTALL.md",
            lambda s: s.replace(
                "composer config allow-plugins.minspec/symple true\ncomposer require --dev minspec/uxor-companion",
                "composer require --dev minspec/uxor-companion\ncomposer config allow-plugins.minspec/symple true",
            ),
        )
        self.assertRegex(
            reversed_md,
            r"INSTALL\.md runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        # Approval placed in an earlier separate section cannot satisfy a later section's composer require.
        cross_section_md = self._mutate(
            "README.md",
            lambda s: s.replace(
                "composer config allow-plugins.minspec/symple true\ncomposer require --dev minspec/uxor-companion",
                "composer config allow-plugins.minspec/symple true\n```\n\n#### Install step\n\n```bash\ncomposer require --dev minspec/uxor-companion",
            ),
        )
        self.assertRegex(
            cross_section_md,
            r"README\.md runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )

        # Valid two-block setup within the same visible section (approval block before require block) is accepted.
        split_same_section_md = self._mutate(
            "README.md",
            lambda s: s.replace(
                "composer config allow-plugins.minspec/symple true\ncomposer require --dev minspec/uxor-companion",
                "composer config allow-plugins.minspec/symple true\n```\n\nThen install:\n\n```bash\ncomposer require --dev minspec/uxor-companion",
            ),
        )
        self.assertEqual(split_same_section_md, "")

        split_same_section_landing = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                '<pre><code>composer config allow-plugins.symfony/ai-mate-composer-plugin true\n'
                "composer config allow-plugins.minspec/symple true</code></pre>"
                "<p>Then install:</p>"
                "<pre><code>composer require --dev minspec/uxor-companion</code></pre>",
            ),
        )
        self.assertEqual(split_same_section_landing, "")

    def test_template_html_parser_handles_quoted_gt_in_attributes_and_cross_heading_boundaries(self) -> None:
        landing = "website/templates/pages/index.html.twig"
        inline_placeholder = '<pre tabindex="0"><code>{{ quickstart_agent_commands|join("\\n") }}</code></pre>'

        # Quoted `>` inside HTML attributes on <pre>, <p>, and <a> must not terminate tags early or leak attribute text as prose.
        quoted_gt_valid = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                '<p data-note="x > composer require --dev minspec/uxor-companion">Run setup:</p>'
                '<pre data-title="a > b" tabindex="0"><code>composer config allow-plugins.symfony/ai-mate-composer-plugin true\n'
                "composer config allow-plugins.minspec/symple true\n"
                "composer require --dev minspec/uxor-companion</code></pre>",
            ).replace(
                '<a href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a>',
                '<a title="guide > companions" href="{{ path(\'app_guide\', {name: \'install\'}) }}#optional-companion-packages">Optional companion packages</a>',
            ),
        )
        self.assertEqual(quoted_gt_valid, "")

        # Approval placed before a heading in HTML cannot satisfy a composer require after the heading.
        cross_heading_html = self._mutate(
            landing,
            lambda s: s.replace(
                inline_placeholder,
                '<pre><code>composer config allow-plugins.symfony/ai-mate-composer-plugin true\n'
                "composer config allow-plugins.minspec/symple true</code></pre>"
                "<h4>Install step</h4>"
                "<pre><code>composer require --dev minspec/uxor-companion</code></pre>",
            ),
        )
        self.assertRegex(
            cross_heading_html,
            r"website/templates/pages/index\.html\.twig runs composer require for minspec/uxor-companion without configuring required allow-plugins\.minspec/symple before composer require",
        )


if __name__ == "__main__":
    unittest.main()
